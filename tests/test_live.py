"""Opt-in public Samplelib download, never a social-platform verification."""
import os
import time
import pytest
from test_auth import factory, TOKEN
from test_jobs import H, URL

@pytest.mark.skipif(os.environ.get('LIVE_MEDIA')!='1',reason='LIVE_MEDIA=1 ile gerçek ağ testi')
@pytest.mark.parametrize('fmt',['mp4','mp3'])
def test_live_samplelib(tmp_path,monkeypatch,fmt):
    app=factory(tmp_path,monkeypatch);c=app.test_client()
    c.post('/login',json={'key':TOKEN},headers=H)
    r=c.post('/api/jobs',json={'url':URL,'format':fmt},headers=H)
    assert r.status_code==202
    ident=r.json['id']; deadline=time.monotonic()+310
    try:
        while time.monotonic()<deadline:
            job=c.get('/api/jobs/'+ident).json
            if job['status'] in ('ready','error'): break
            time.sleep(.3)
        assert job['status']=='ready',job
        r=c.get(job['download_url'])
        assert r.status_code==200 and len(r.data)>1000
        from worker import validate_output
        path=validate_output(tmp_path/ident,fmt)
        print(f'SAMPLELIB {fmt}: {path.stat().st_size} bytes; ffprobe doğrulandı; HTTP {r.status_code}')
        r.close()
    finally: app.extensions['jobs'].close()
