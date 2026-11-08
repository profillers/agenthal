import threading
import time
from pathlib import Path
from uuid import uuid4
from test_auth import factory, TOKEN

H={'X-AgentHAL':'1','Origin':'http://localhost'}
URL='https://samplelib.com/lib/preview/mp4/sample-5s.mp4'

def login(c): c.post('/login',json={'key':TOKEN},headers=H)
def poll(c, ident):
    for _ in range(100):
        data=c.get('/api/jobs/'+ident).json
        if data['status'] in ('ready','error'): return data
        time.sleep(.02)
    raise AssertionError('job never completed')

def test_jobs_slice(tmp_path, monkeypatch):
    app=factory(tmp_path,monkeypatch)
    c=app.test_client(); login(c)
    if 'jobs' in app.extensions:
        app.extensions['jobs'].runner=lambda *a: (_ for _ in ()).throw(RuntimeError('offline'))
    assert c.post('/api/jobs',json={'url':URL,'format':'mp4'},headers=H).status_code==202, 'async endpoint missing'
    manager=app.extensions['jobs']
    manager.close()

def test_jobs_lifecycle(tmp_path,monkeypatch):
    app=factory(tmp_path,monkeypatch); m=app.extensions['jobs']
    c=app.test_client()
    assert c.post('/api/jobs',json={'url':URL,'format':'mp4'},headers=H).status_code==401
    assert c.get('/download/'+str(uuid4())).status_code==401
    login(c)
    for data in [[],{}, {'url':URL,'format':'exe'},{'url':'https://127.0.0.1','format':'mp4'}]:
        assert c.post('/api/jobs',json=data,headers=H).status_code==400
    def output(url,fmt,directory):
        from worker import validate_output
        import subprocess,shutil
        dest=Path(directory)/('media.'+fmt)
        args=[shutil.which('ffmpeg'),'-v','error','-f','lavfi','-i','color=size=160x90:rate=1','-f','lavfi','-i','sine=frequency=400','-t','1','-c:v','mpeg4','-c:a','aac',str(dest)]
        subprocess.run(args,check=True,timeout=15)
        return validate_output(directory,fmt)
    m.runner=output
    r=c.post('/api/jobs',json={'url':URL,'format':'mp4'},headers=H)
    ident=r.json['id']; ready=poll(c,ident)
    assert ready['download_url']=='/download/'+ident
    r=c.get(ready['download_url'])
    assert r.status_code==200 and r.mimetype=='video/mp4' and 'attachment' in r.headers['Content-Disposition']
    r.close()
    assert c.get('/download/not-a-uuid').status_code==404
    def fail(*args): raise TimeoutError('zaman')
    m.runner=fail
    ident2=c.post('/api/jobs',json={'url':URL,'format':'mp4'},headers=H).json['id']
    assert poll(c,ident2)['status']=='error'
    assert c.get('/download/'+ident2).status_code==409
    m.cleanup(now=time.time()+3601)
    assert c.get('/api/jobs/'+ident).status_code==404
    m.close()

def test_capacity_cleanup(tmp_path,monkeypatch):
    orphan=tmp_path/str(uuid4()); orphan.mkdir(); (orphan/'media.part').write_bytes(b'x')
    unrelated=tmp_path/'keep'; unrelated.mkdir()
    app=factory(tmp_path,monkeypatch); m=app.extensions['jobs']
    assert not orphan.exists() and unrelated.exists()
    gate=threading.Event(); lock=threading.Lock(); active=0; highest=0
    def block(*args):
        nonlocal active,highest
        with lock: active+=1; highest=max(highest,active)
        gate.wait(5)
        with lock: active-=1
        raise RuntimeError('test')
    m.runner=block
    c=app.test_client(); login(c)
    ids=[]
    for _ in range(12):
        r=c.post('/api/jobs',json={'url':URL,'format':'mp3'},headers=H)
        assert r.status_code==202
        ids.append(r.json['id'])
    assert c.post('/api/jobs',json={'url':URL,'format':'mp3'},headers=H).status_code==429
    time.sleep(.1); assert highest==2
    m.cleanup(now=time.time()+7200)
    assert len(m.records)==12
    gate.set()
    for ident in ids: assert poll(c,ident)['status']=='error'
    m.cleanup(now=time.time()+7200); assert not m.records
    m.close()
