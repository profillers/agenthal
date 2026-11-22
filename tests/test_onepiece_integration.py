"""Published catalog excludes retired feeds without removing the other tools."""
import json
from pathlib import Path

import pytest
from test_auth import factory, TOKEN


@pytest.mark.parametrize('authenticated', [False, True])
def test_retired_feeds_absent_from_hub_and_other_applications_preserved(tmp_path, monkeypatch, authenticated):
    app = factory(tmp_path, monkeypatch)
    app.config['PREPPER_MANIFEST'] = str(tmp_path / 'missing-library.json')
    try:
        client = app.test_client()
        if authenticated:
            assert client.post('/login', json={'key': TOKEN}, headers={
                'X-AgentHAL': '1', 'Origin': 'http://localhost'}).status_code == 200
        home = client.get('/')
        assert home.status_code == 200
        html = home.get_data(as_text=True)
        catalog = json.loads((Path(__file__).resolve().parents[1] / 'app_catalog.json').read_text())
        assert not {'one-piece', 'mobilite'} & {item['id'] for item in catalog}
        for retired in ('/one-piece/', '/mobilite/', 'One Piece Takibi', 'COP31'):
            assert retired not in html
        assert {item['id'] for item in catalog} == {
            'cepte', 'uygulama-cevirici', 'dosya-donustur', 'hazirlik'}
        for item in catalog:
            assert f'href="{item["path"]}"' in html
            response = client.get(item['path'])
            # Without an installed manifest HAS retains its safe unavailable page.
            expected = 503 if authenticated and item['id'] == 'hazirlik' else 200
            assert response.status_code == expected
            assert ('id="login-form"' in response.get_data(as_text=True)) is not authenticated
        assert client.get('/health').get_json() == {'status': 'ok'}
    finally:
        app.extensions['jobs'].close()
