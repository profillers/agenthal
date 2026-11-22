"""Retired feeds must stay unreachable through the normal production factory."""
import json

import pytest
from test_auth import factory, TOKEN
from test_mobility import sample
from test_onepiece import synthetic_feed


@pytest.fixture
def retired_site(tmp_path, monkeypatch):
    # Valid existing content must not make a retired endpoint accessible.
    onepiece = tmp_path / 'onepiece.json'
    mobility = tmp_path / 'mobility.json'
    media = tmp_path / 'media'
    media.mkdir()
    onepiece.write_text(json.dumps(synthetic_feed()), encoding='utf-8')
    mobility.write_text(json.dumps(sample()), encoding='utf-8')
    cover = media / 'test-cover.webp'
    cover.write_bytes(b'RIFF\x04\x00\x00\x00WEBP')
    originals = {path: path.read_bytes() for path in (onepiece, mobility, cover)}
    app = factory(tmp_path / 'jobs', monkeypatch)
    app.config.update(ONEPIECE_DATA_FILE=str(onepiece),
                      ONEPIECE_MEDIA_DIR=str(media), MOBILITY_DATA_FILE=str(mobility))
    try:
        yield app, app.test_client()
    finally:
        app.extensions['jobs'].close()
        assert all(path.read_bytes() == content for path, content in originals.items())


@pytest.mark.parametrize('authenticated', [False, True])
@pytest.mark.parametrize('method', ['GET', 'HEAD', 'OPTIONS', 'POST', 'PUT', 'DELETE'])
@pytest.mark.parametrize('path', [
    '/one-piece/', '/one-piece', '/one-piece/media/test-cover.webp',
    '/one-piece/media/nested/old.jpg', '/one-piece/media/',
    '/api/onepiece', '/api/onepiece/',
    '/mobilite/', '/mobilite', '/mobilite/?konu=cop31',
    '/api/mobility', '/api/mobility/',
])
def test_retired_feed_urls_never_serve_or_redirect(retired_site, authenticated, method, path):
    app, client = retired_site
    headers = {'X-AgentHAL': '1', 'Origin': 'http://localhost'}
    if authenticated:
        assert client.post('/login', json={'key': TOKEN}, headers=headers).status_code == 200
    response = client.open(path, method=method, json={}, headers=headers)
    assert response.status_code in (404, 410), (method, path, response.status_code)
    assert 'Location' not in response.headers
    assert response.headers['Cache-Control'] == 'no-store'
    assert b'SYNTHETIC TEST CHAPTER' not in response.data
    assert 'Sentetik elektrikli haber' not in response.get_data(as_text=True)
    assert b'RIFF' not in response.data


def test_default_route_map_has_no_legacy_feed_registration(retired_site):
    app, _ = retired_site
    for rule in app.url_map.iter_rules():
        assert not rule.rule.startswith(('/one-piece', '/api/onepiece', '/mobilite', '/api/mobility'))
        assert rule.endpoint not in {'onepiece_page', 'onepiece_api', 'onepiece_media',
                                     'mobility_page', 'mobility_api'}
