"""Application integration gates; source generator has separate unit tests."""
import io
import json
import zipfile
from test_auth import factory, TOKEN

HEADERS = {'X-AgentHAL': '1', 'Origin': 'http://localhost'}
PAYLOAD = {'url':'https://example.com/', 'name':'Deneme Uygulaması', 'app_id':'com.agenthal.deneme', 'platform':'webos', 'version':'1.0.0','rights_confirmed':True}

def test_generator_registered_and_catalogued_without_changing_auth(tmp_path, monkeypatch):
    app = factory(tmp_path, monkeypatch)
    try:
        c = app.test_client()
        home = c.get('/')
        assert b'/uygulama-cevirici/' in home.data
        r = c.get('/uygulama-cevirici/')
        assert r.status_code == 200
        assert b'login-form' in r.data
        assert "script-src 'self'" in r.headers['Content-Security-Policy']
        assert c.post('/api/sitewrap/export', json=PAYLOAD, headers=HEADERS).status_code == 401
        assert c.post('/login', json={'key':TOKEN}, headers=HEADERS).status_code == 200
        r = c.get('/uygulama-cevirici/')
        assert b'wrap-form' in r.data and TOKEN.encode() not in r.data
        assert c.post('/api/sitewrap/export', json=PAYLOAD).status_code == 403
        assert c.post('/api/sitewrap/export', json=PAYLOAD, headers={**HEADERS,'Origin':'https://evil.example'}).status_code == 403
        for platform in ['webos','android','ios']:
            r = c.post('/api/sitewrap/export', json={**PAYLOAD,'platform':platform}, headers=HEADERS)
            assert r.status_code == 200, r.data
            z = zipfile.ZipFile(io.BytesIO(r.data))
            assert z.testzip() is None
            assert any(name.endswith('README.md') for name in z.namelist())
        assert c.get('/cepte/').status_code == 200
        assert c.get('/health').json == {'status':'ok'}
    finally:
        app.extensions['jobs'].close()
