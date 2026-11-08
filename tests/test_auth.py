import importlib
import pytest

TOKEN = 'test-only-random-token-abcdef0123456789'

def factory(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_TOKEN', TOKEN)
    from app import create_app
    return create_app({'TESTING': True, 'DATA_DIR': str(tmp_path)})

def test_auth_slice(tmp_path, monkeypatch):
    assert importlib.util.find_spec('app') is not None, 'auth application missing'
    from app import create_app
    monkeypatch.delenv('SITE_TOKEN', raising=False)
    with pytest.raises(RuntimeError): create_app({'DATA_DIR': str(tmp_path)})
    monkeypatch.setenv('SITE_TOKEN', 'short')
    with pytest.raises(RuntimeError): create_app({'DATA_DIR': str(tmp_path)})
    app = factory(tmp_path, monkeypatch)
    c = app.test_client()
    assert c.get('/health').json == {'status':'ok'}
    assert c.get('/').status_code == 200
    assert c.get('/api/jobs/00000000-0000-4000-8000-000000000000').status_code == 401
    assert c.post('/login', json={'key':TOKEN}).status_code == 403
    h = {'X-AgentHAL':'1', 'Origin':'http://localhost'}
    assert c.post('/login', json={'key':TOKEN}, headers={**h,'Origin':'https://evil.test'}).status_code == 403
    assert c.post('/login', json={'key':'wrong'},headers=h).status_code == 401
    r = c.post('/login',json={'key':TOKEN},headers=h)
    assert r.status_code == 200
    assert 'HttpOnly' in r.headers['Set-Cookie'] and 'SameSite=Lax' in r.headers['Set-Cookie']
    assert TOKEN.encode() not in c.get('/').data
    r = c.get('/?key='+TOKEN, base_url='https://localhost')
    assert r.status_code == 303 and r.headers['Location'] == '/'
    assert 'Secure;' in r.headers['Set-Cookie']
    for path in ['/', '/health', '/missing']:
        r = c.get(path)
        assert r.headers['X-Content-Type-Options']=='nosniff'
        assert r.headers['Referrer-Policy']=='no-referrer'
        assert 'no-store' in r.headers['Cache-Control']
        assert "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
