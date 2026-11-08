from test_auth import factory, TOKEN
from test_jobs import H

def test_ui_slice(tmp_path,monkeypatch):
    app=factory(tmp_path,monkeypatch); c=app.test_client()
    r=c.get('/')
    assert b'<html lang="tr"' in r.data, 'Turkish UI missing'
    assert b'href="/cepte/"' in r.data
    assert b'type="search"' in r.data
    assert TOKEN.encode() not in r.data
    login = c.get('/cepte/')
    assert b'type="password"' in login.data and b'id="login-form"' in login.data
    c.post('/login',json={'key':TOKEN},headers=H)
    page=c.get('/cepte/').get_data(as_text=True)
    for text in ['AgentHAL','Cepte','id="url"','id="job-form"','value="mp4"','value="mp3"','aria-live="polite"','150 MB','30 dakika','1 saat','YouTube','Instagram','Facebook','TikTok','Vimeo','archive.org']:
        assert text in page
    assert TOKEN not in page
    js=c.get('/static/app.js').get_data(as_text=True)
    assert 'X-AgentHAL' in js and 'textContent' in js and 'innerHTML' not in js
    assert 'setTimeout' in js and '/api/jobs/' in js
    css=c.get('/static/app.css').get_data(as_text=True)
    assert '@media' in css and '44px' in css
    assert b'portal.js' in r.data
    portal_js=c.get('/static/portal.js').get_data(as_text=True)
    assert 'innerHTML' not in portal_js
    app.extensions['jobs'].close()
