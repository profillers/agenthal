import json
import subprocess
import shutil
import sys
import time
from pathlib import Path
import pytest
from test_auth import factory,TOKEN
from test_jobs import H


def test_untrusted_auth_values(tmp_path,monkeypatch):
    app=factory(tmp_path,monkeypatch);c=app.test_client()
    for value in ['şifre','🔑',123,None]:
        assert c.post('/login',json={'key':value},headers=H).status_code==401
    assert c.get('/?key=%C5%9Fifre').status_code==303
    c.set_cookie('agenthal','şifre')
    assert c.get('/api/jobs/anything').status_code==401
    app.extensions['jobs'].close()


def test_probe_and_workdir_bounds(tmp_path,monkeypatch):
    import worker
    from worker import validate_output,run_child
    dest=tmp_path/'media.mp3'; dest.write_bytes(b'fake')
    with pytest.raises(ValueError): validate_output(tmp_path,'mp3')
    def timeout(*a,**kw):
        assert kw['timeout']==15
        raise subprocess.TimeoutExpired(a[0],15)
    monkeypatch.setattr(subprocess,'run',timeout)
    with pytest.raises(ValueError): validate_output(tmp_path,'mp3')
    monkeypatch.setattr(worker,'WORK_BYTES',1024)
    with pytest.raises(RuntimeError,match='alanı'):
        run_child([sys.executable,'-c',"open('large','wb').write(b'x'*2048);import time;time.sleep(5)"],tmp_path,wall=2)


def test_oversize_input_and_invalid_download(tmp_path,monkeypatch):
    app=factory(tmp_path,monkeypatch);c=app.test_client()
    c.post('/login',json={'key':TOKEN},headers=H)
    assert c.post('/api/jobs',json={'url':'x'*5000,'format':'mp4'},headers=H).status_code==413
    assert c.post('/api/jobs',json={'url':'x','format':'mp4'},headers={**H,'Sec-Fetch-Site':'cross-site'}).status_code==403
    assert c.get('/download/../../etc/passwd').status_code==404
    app.extensions['jobs'].close()
