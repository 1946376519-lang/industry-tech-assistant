"""Offline package/security contracts; these checks do not run Docker or a GPU."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'deploy' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_fixture(tmp_path):
    source = tmp_path / 'source'
    shutil.copytree(ROOT / 'deploy', source / 'deploy')
    for name in ('app/main.py', 'app/config.py', 'app/runtime_model_protection.py', 'app/patent_source_cache.py',
                 'app/openalex_access.py', 'app/paper_rerank.py', 'app/static/paper-recovery.mjs',
                 'app/static/index.html', 'app/static/team-projects.mjs', 'app/static/project-export.mjs',
                 'app/static/workbench.mjs', 'app/static/uipro.css', 'app/static/workbench-summary.mjs',
                 'bge_service/main.py', 'bge_service/engine.py',
                 'requirements.txt', 'requirements-reranker.txt'):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('public runtime fixture\n', encoding='utf-8')
    return source


def private_fixture(tmp_path):
    private = tmp_path / 'private'
    private.mkdir(mode=0o700)
    contents = {
        'compose.env': 'SITE_DOMAIN=team.company.test\nPRIVATE_CONFIG_DIR=/srv/team-private\nBGE_WEIGHTS_DIR=/srv/fixed-bge\n',
        'app.env': 'DEEPSEEK_API_KEY=\nOPENALEX_API_KEY=\n',
        # Synthetic, structurally valid bcrypt strings. No test authentication is claimed.
        'auth.env': ''.join(f'BASIC_AUTH_HASH_{i}=$2b$14$' + chr(64+i)*53 + '\n' for i in range(1, 6)),
    }
    for name, value in contents.items():
        path = private / name
        path.write_text(value, encoding='utf-8')
        path.chmod(0o600)
    return private


def test_bundle_allowlist_excludes_local_secrets_results_weights_and_private_exports(tmp_path):
    package = load('package')
    source = source_fixture(tmp_path)
    secret_names = ('.env', '.env.production', '.git/config', '.venv/private.py',
                    'outputs/export.json', 'output/result.json', 'weights/model.safetensors',
                    'private/export.html', 'app/static/private-export.html',
                    'app/static/project-export.json', 'deploy/auth.env',
                    'deploy/private/app.env', 'app/__pycache__/main.pyc',
                    'demo/fixture.mjs', 'tests/fixtures/project.json',
                    'app/static/demo/fixture.mjs', 'app/static/workbench.css')
    for name in secret_names:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('PRIVATE_EXPORT_SENTINEL', encoding='utf-8')
    output = tmp_path / 'release.zip'
    result = package.build_bundle(source, output)
    with zipfile.ZipFile(output) as archive:
        assert 'app/static/team-projects.mjs' in archive.namelist()
        assert 'app/static/project-export.mjs' in archive.namelist()
        manifest = json.loads(archive.read('BUNDLE-MANIFEST.json'))
        manifest_paths = {row['path'] for row in manifest['files']}
        assert {'app/static/workbench.mjs', 'app/static/uipro.css',
                'app/static/workbench-summary.mjs'} <= manifest_paths
        assert 'deploy/compose.yaml' in archive.namelist()
        assert all(name not in archive.namelist() for name in secret_names)
        assert all(b'PRIVATE_EXPORT_SENTINEL' not in archive.read(name) for name in archive.namelist())
    assert result['sha256'] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert package.verify_bundle(output)['file_count'] > 10


@pytest.mark.parametrize('name', [
    'app/openalex_access.py', 'app/paper_rerank.py', 'app/static/paper-recovery.mjs',
    'app/patent_source_cache.py',
    'app/static/workbench.mjs', 'app/static/uipro.css', 'app/static/workbench-summary.mjs',
])
def test_bundle_refuses_missing_workbench_runtime_before_writing_output(tmp_path, name):
    package = load('package')
    source = source_fixture(tmp_path)
    (source / name).unlink()
    output = tmp_path / 'release.zip'
    with pytest.raises(ValueError, match='required source files missing'):
        package.build_bundle(source, output)
    assert not output.exists()
    assert not output.with_suffix('.zip.sha256').exists()


@pytest.mark.parametrize('name', [
    'app/openalex_access.py', 'app/paper_rerank.py', 'app/static/paper-recovery.mjs',
    'app/patent_source_cache.py',
    'app/static/workbench.mjs', 'app/static/uipro.css', 'app/static/workbench-summary.mjs',
])
def test_bundle_verify_refuses_missing_workbench_runtime_even_with_matching_manifest(tmp_path, name):
    package = load('package')
    output = tmp_path / 'release.zip'
    package.build_bundle(source_fixture(tmp_path), output)
    with zipfile.ZipFile(output) as archive:
        entries = {entry: archive.read(entry) for entry in archive.namelist() if entry != name}
    manifest = json.loads(entries['BUNDLE-MANIFEST.json'])
    manifest['files'] = [row for row in manifest['files'] if row['path'] != name]
    entries['BUNDLE-MANIFEST.json'] = json.dumps(manifest).encode('utf-8')
    with zipfile.ZipFile(output, 'w') as archive:
        for entry, raw in entries.items():
            archive.writestr(entry, raw)
    with pytest.raises(ValueError, match='integrity'):
        package.verify_bundle(output)


def test_bundle_detects_modified_member_and_refuses_overwrite(tmp_path):
    package = load('package')
    source = source_fixture(tmp_path)
    output = tmp_path / 'release.zip'
    package.build_bundle(source, output)
    with pytest.raises(FileExistsError):
        package.build_bundle(source, output)
    with zipfile.ZipFile(output) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    entries['app/main.py'] = b'altered source'
    with zipfile.ZipFile(output, 'w') as archive:
        for name, value in entries.items():
            archive.writestr(name, value)
    with pytest.raises(ValueError, match='integrity'):
        package.verify_bundle(output)


def test_bundle_rejects_extra_member_even_when_manifest_is_unchanged(tmp_path):
    package = load('package')
    output = tmp_path / 'release.zip'
    package.build_bundle(source_fixture(tmp_path), output)
    with zipfile.ZipFile(output, 'a') as archive:
        archive.writestr('deploy/app.env', 'PRIVATE_EXPORT_SENTINEL')
    with pytest.raises(ValueError, match='integrity'):
        package.verify_bundle(output)


def test_bundle_refuses_symlinked_runtime_file(tmp_path):
    package = load('package')
    source = source_fixture(tmp_path)
    target = tmp_path / 'outside.py'
    target.write_text('PRIVATE_EXPORT_SENTINEL', encoding='utf-8')
    link = source / 'app/main.py'
    link.unlink()
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip('Creating symlinks needs Windows developer mode or permission')
    with pytest.raises(ValueError, match='source'):
        package.build_bundle(source, tmp_path / 'release.zip')


def test_private_preflight_accepts_five_distinct_hashes_without_a_model_key(tmp_path):
    result = load('check_config').validate_private_config(private_fixture(tmp_path))
    assert result == {'configured_members': 5, 'model_configured': False}


@pytest.mark.parametrize('case', ['missing_hash', 'duplicate_hash', 'plaintext', 'placeholder', 'duplicate_key', 'model_override'])
def test_private_preflight_refuses_invalid_credentials_or_runtime_overrides_without_echo(tmp_path, case):
    check = load('check_config')
    private = private_fixture(tmp_path)
    path = private / 'auth.env'
    value = path.read_text(encoding='utf-8')
    if case == 'missing_hash':
        value = '\n'.join(value.splitlines()[:4])
    elif case == 'duplicate_hash':
        value = value.replace('$2b$14$'+'B'*53, '$2b$14$'+'A'*53)
    elif case == 'plaintext':
        value = value.replace('$2b$14$'+'A'*53, 'PRIVATE_PASSWORD_SENTINEL')
    elif case == 'placeholder':
        value = value.replace('$2b$14$'+'A'*53, 'REPLACE_WITH_HASH')
    elif case == 'duplicate_key':
        value += value.splitlines()[0]+'\n'
    elif case == 'model_override':
        (private / 'app.env').write_text('MODEL_RUNTIME_PROTECTION_ENABLED=false\n', encoding='utf-8')
    path.write_text(value, encoding='utf-8')
    with pytest.raises(ValueError) as error:
        check.validate_private_config(private)
    assert 'PRIVATE_PASSWORD_SENTINEL' not in str(error.value)


def test_compose_publishes_only_tls_proxy_and_preserves_loopback_bge_and_budget_volume():
    config = json.loads((ROOT/'deploy/compose.yaml').read_text(encoding='utf-8'))
    services = config['services']
    assert {name for name, value in services.items() if value.get('ports')} == {'caddy'}
    assert services['bge']['network_mode'] == 'service:app'
    assert 'networks' not in services['bge']
    for name in ('app', 'bge'):
        command = services[name]['command']
        assert command[command.index('--workers')+1] == '1'
        assert services[name]['deploy']['replicas'] == 1
    app = services['app']
    assert app['environment']['MODEL_RUNTIME_PROTECTION_ENABLED'] == 'true'
    assert app['environment']['MODEL_RUNTIME_DAILY_BUDGET_CNY'] == '2'
    assert app['environment']['RERANKER_BASE_URL'] == 'http://127.0.0.1:8765'
    assert any(v['type']=='volume' and v['target']=='/runtime' for v in app['volumes'])
    mount = next(v for v in services['bge']['volumes'] if v['target']=='/models/bge')
    assert mount['read_only'] is True and mount['bind']['create_host_path'] is False
    assert services['bge']['environment']['HF_HUB_OFFLINE'] == '1'
    assert config['networks']['backend']['internal'] is True


def test_checked_in_private_templates_are_not_accepted_as_live_configuration(tmp_path):
    private = tmp_path/'private'
    private.mkdir(mode=0o700)
    for name in ('compose.env', 'auth.env', 'app.env'):
        path = private/name
        shutil.copyfile(ROOT/'deploy/examples'/f'{name}.example', path)
        path.chmod(0o600)
    with pytest.raises(ValueError):
        load('check_config').validate_private_config(private)


def test_deployed_uvicorn_preserves_https_when_canonicalizing_a_route():
    import uvicorn
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    command = json.loads((ROOT/'deploy/compose.yaml').read_text(encoding='utf-8'))['services']['app']['command']
    allowed = command[command.index('--forwarded-allow-ips')+1] if '--forwarded-allow-ips' in command else None
    configured = uvicorn.Config(create_app(Settings()), log_config=None,
        proxy_headers='--proxy-headers' in command and '--no-proxy-headers' not in command,
        forwarded_allow_ips=allowed, lifespan='off')
    configured.load()
    with TestClient(configured.loaded_app) as client:
        response = client.get('/healthz/', follow_redirects=False,
            headers={'Host':'team.company.test', 'X-Forwarded-Proto':'https'})
    assert response.status_code == 307
    assert response.headers['location'] == 'https://team.company.test/healthz'
