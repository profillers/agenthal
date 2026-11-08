import json
import pytest
from jinja2 import DictLoader
from test_auth import factory, TOKEN


def test_hub_and_tool_have_separate_routes(tmp_path, monkeypatch):
    app = factory(tmp_path, monkeypatch)
    app.jinja_loader = DictLoader({
        'index.html': 'OLD_TOOL',
        'portal.html': 'HUB{% for item in apps %}<a href="{{ item.path }}">{{ item.name }}</a>{% endfor %}',
        'cepte.html': 'TOOL authenticated={{ authenticated }}',
    })
    try:
        c = app.test_client()
        home = c.get('/')
        assert home.status_code == 200
        assert home.get_data(as_text=True).startswith('HUB'), 'root must render application catalog'
        assert 'href="/cepte/"' in home.get_data(as_text=True)
        assert c.get('/cepte/').get_data(as_text=True) == 'TOOL authenticated=False'
        c.post('/login', json={'key': TOKEN}, headers={'X-AgentHAL': '1', 'Origin': 'http://localhost'})
        assert c.get('/cepte/').get_data(as_text=True) == 'TOOL authenticated=True'
        assert c.get('/?key=' + TOKEN).location == '/'
        assert c.get('/cepte/?key=' + TOKEN).location == '/cepte/'
    finally:
        app.extensions['jobs'].close()


def test_catalog_changes_are_reflected_without_route_edits(tmp_path, monkeypatch):
    app = factory(tmp_path, monkeypatch)
    registry = tmp_path / 'apps.json'
    registry.write_text(json.dumps([{
        'id': 'notes', 'name': 'Notlar', 'description': 'Kişisel not aracı.',
        'category': 'Üretkenlik', 'path': '/notlar/', 'icon': 'notes', 'formats': [],
    }]))
    app.config['APP_CATALOG'] = str(registry)
    app.jinja_loader = DictLoader({'portal.html': '{% for item in apps %}{{ item.name }} {{ item.path }}{% endfor %}'})
    try:
        c = app.test_client()
        assert 'Notlar /notlar/' in c.get('/').get_data(as_text=True)
        registry.write_text('[]')
        assert c.get('/').get_data(as_text=True) == ''
    finally:
        app.extensions['jobs'].close()


@pytest.mark.parametrize('bad_path', ['https://evil.example/', '//evil.example/', '/bad\\\\path/', '/a/../b/', '/?key=bad'])
def test_catalog_rejects_unsafe_app_links(tmp_path, monkeypatch, bad_path):
    app = factory(tmp_path, monkeypatch)
    registry = tmp_path / 'apps.json'
    registry.write_text(json.dumps([{
        'id': 'bad', 'name': 'Bad', 'description': 'Bad entry', 'category': 'Test',
        'path': bad_path, 'icon': 'media', 'formats': [],
    }]))
    app.config['APP_CATALOG'] = str(registry)
    app.jinja_loader = DictLoader({'portal.html': '{{ apps[0].path }}'})
    try:
        response = app.test_client().get('/')
        assert response.status_code == 503
        assert bad_path not in response.get_data(as_text=True)
    finally:
        app.extensions['jobs'].close()
