"""Source-only ZIP builder. No checkout copy, imports of app settings, or network IO."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import stat
import zipfile


MANIFEST = 'BUNDLE-MANIFEST.json'
DEPLOY_FILES = (
    'deploy/README.md', 'deploy/PLAN.md', 'deploy/compose.yaml', 'deploy/Caddyfile',
    'deploy/Dockerfile.app', 'deploy/Dockerfile.bge',
    'deploy/Dockerfile.app.dockerignore', 'deploy/Dockerfile.bge.dockerignore',
    'deploy/requirements-app.lock', 'deploy/requirements-bge.lock',
    'deploy/package.py', 'deploy/check_config.py',
    'deploy/examples/compose.env.example', 'deploy/examples/app.env.example',
    'deploy/examples/auth.env.example',
)
ROOT_FILES = ('requirements.txt', 'requirements-reranker.txt')
REQUIRED_RUNTIME = ('app/main.py', 'app/config.py', 'app/runtime_model_protection.py', 'app/patent_source_cache.py',
                    'app/openalex_access.py', 'app/paper_rerank.py', 'app/static/paper-recovery.mjs',
                    'app/static/index.html', 'app/static/workbench.mjs', 'app/static/uipro.css',
                    'app/static/workbench-summary.mjs',
                    'bge_service/main.py', 'bge_service/engine.py')
PUBLIC_SUFFIXES = {'.html', '.css', '.js', '.mjs', '.svg', '.png', '.ico', '.webp', '.woff2'}
DENIED_PARTS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__', 'outputs', 'output',
                'weights', 'private', 'exports', 'data', '.aws', '.codex', '.agents'}


def _allowed(name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or '\\' in name or any(p in ('', '.', '..') for p in relative.parts):
        return False
    if any(p.casefold() in DENIED_PARTS for p in relative.parts):
        return False
    # The previous visual rollout is withdrawn. Never package its obsolete skin,
    # even if a source directory still contains a leftover copy during upgrade.
    if name == 'app/static/workbench.css':
        return False
    if name in DEPLOY_FILES or name in ROOT_FILES:
        return True
    filename = relative.name.casefold()
    if filename.startswith('.') or any(word in filename for word in ('private', 'secret', 'credential')):
        return False
    if 'export' in filename and relative.suffix not in {'.py', '.js', '.mjs', '.css'}:
        return False
    parts = relative.parts
    return ((len(parts) == 2 and parts[0] in ('app', 'bge_service') and relative.suffix == '.py') or
            (len(parts) == 3 and parts[:2] == ('app', 'static') and relative.suffix in PUBLIC_SUFFIXES))


def _source_bytes(root, name):
    path = root / name
    # Check every component: a directory junction/symlink must not import outside data.
    current = root
    for part in PurePosixPath(name).parts:
        current = current / part
        if current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
            raise ValueError('unsafe source file')
    if not path.resolve().is_relative_to(root) or not path.is_file() or path.stat().st_size > 8*1024*1024:
        raise ValueError('invalid source file')
    return path.read_bytes()


def build_bundle(source_root, output):
    root = Path(source_root).resolve(strict=True)
    output = Path(output)
    checksum_path = output.with_suffix(output.suffix + '.sha256')
    if output.exists() or checksum_path.exists():
        raise FileExistsError('release output already exists')
    names = set(DEPLOY_FILES + ROOT_FILES)
    for folder in ('app', 'bge_service', 'app/static'):
        directory = root / folder
        for path in directory.iterdir():
            name = path.relative_to(root).as_posix()
            if _allowed(name):
                names.add(name)
    if not set(REQUIRED_RUNTIME) <= names:
        raise ValueError('required source files missing')
    entries = {name: _source_bytes(root, name) for name in sorted(names)}
    if sum(map(len, entries.values())) > 32*1024*1024:
        raise ValueError('source bundle exceeds limit')
    manifest = {
        'schema_version': 'team-source-bundle/1.0',
        'kind': 'source_only_not_a_tested_deployment',
        'excluded': ['credentials', 'private exports', 'results', 'virtual environments',
                     'model weights', 'Git history', 'package installations'],
        'files': [{'path': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                  for name, raw in entries.items()],
    }
    entries[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode('utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in entries.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 10, 25, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, raw)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    with checksum_path.open('x', encoding='ascii') as stream:
        stream.write(f'{digest}  {output.name}\n')
    return {'file_count': len(manifest['files']), 'sha256': digest}


def verify_bundle(path):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or MANIFEST not in names:
                raise ValueError()
            manifest = json.loads(archive.read(MANIFEST))
            if manifest['schema_version'] != 'team-source-bundle/1.0':
                raise ValueError()
            rows = manifest['files']
            expected = [row['path'] for row in rows]
            if len(expected) != len(set(expected)) or set(names) != set(expected) | {MANIFEST}:
                raise ValueError()
            if not set(REQUIRED_RUNTIME + DEPLOY_FILES + ROOT_FILES) <= set(expected):
                raise ValueError()
            for row in rows:
                name = row['path']
                if not _allowed(name) or archive.getinfo(name).file_size > 8*1024*1024:
                    raise ValueError()
                raw = archive.read(name)
                if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
                    raise ValueError()
        return {'file_count': len(rows), 'integrity': 'matched_manifest_not_source_authentication'}
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        raise ValueError('bundle integrity check failed') from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    build = sub.add_parser('build')
    build.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1])
    build.add_argument('--output', type=Path, required=True)
    verify = sub.add_parser('verify')
    verify.add_argument('archive', type=Path)
    args = parser.parse_args()
    result = build_bundle(args.source, args.output) if args.operation == 'build' else verify_bundle(args.archive)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
