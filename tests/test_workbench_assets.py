"""Offline checks for release URLs and the compatible legacy asset aliases."""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import STATIC, create_app


@pytest.mark.parametrize('prefix', [
    '/assets/20261025-paper-recovery',
    '/assets/20261025-uipro-live',
    '/assets/20261025-uipro',
    '/assets/20261025-complete-demo',
    '/assets/20261025-team-trial',
    '/static',
])
def test_release_and_legacy_aliases_serve_the_local_module_graph_with_browser_mime_types(prefix):
    resources = list(STATIC.glob('*.mjs')) + list(STATIC.glob('*.css'))
    assert resources
    with TestClient(create_app(Settings())) as client:
        for resource in resources:
            response = client.get(f'{prefix}/{resource.name}')
            assert response.status_code == 200, resource.name
            assert response.content == resource.read_bytes(), resource.name
            media_type = response.headers['content-type'].split(';')[0]
            expected = 'text/javascript' if resource.suffix == '.mjs' else 'text/css'
            assert media_type == expected, resource.name


def test_superseded_workbench_release_path_is_no_longer_served():
    with TestClient(create_app(Settings())) as client:
        response = client.get('/assets/20261025-workbench/app.mjs')
        assert response.status_code == 404


def test_home_uses_current_uipro_skin_and_versioned_entry_module():
    with TestClient(create_app(Settings())) as client:
        home = client.get('/')
        assert home.status_code == 200
        assert '/assets/20261025-paper-recovery/uipro.css' in home.text
        assert '/assets/20261025-paper-recovery/app.mjs' in home.text
        assert '/assets/20261025-workbench/' not in home.text
        assert 'workbench.css' not in home.text
        for name in ('uipro.css', 'app.mjs'):
            response = client.get(f'/assets/20261025-paper-recovery/{name}')
            assert response.status_code == 200
            assert response.content == (STATIC / name).read_bytes()
