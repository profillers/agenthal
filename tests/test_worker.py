import importlib
import os
import sys
import time
import subprocess
from pathlib import Path
import pytest


def test_worker_slice(tmp_path, monkeypatch):
    assert importlib.util.find_spec('worker') is not None, 'bounded worker missing'
    from worker import run_child, child_env, validate_output, options, media_filter
    monkeypatch.setenv('SITE_TOKEN','must-not-leak')
    assert 'SITE_TOKEN' not in child_env()
    assert not any(k.lower().endswith('_proxy') for k in child_env())
    pidfile = tmp_path/'pid'
    script = "import subprocess,time; p=subprocess.Popen(['sleep','30']);open(%r,'w').write(str(p.pid));time.sleep(30)" % str(pidfile)
    start=time.monotonic()
    with pytest.raises(TimeoutError): run_child([sys.executable,'-c',script], tmp_path, wall=0.5)
    assert time.monotonic()-start<4
    if pidfile.exists():
        pid=pidfile.read_text()
        stat=Path('/proc')/pid/'stat'
        assert not stat.exists() or stat.read_text().split()[2]=='Z'
    assert run_child([sys.executable,'-c','pass'], tmp_path, wall=2)==0
    with pytest.raises(RuntimeError): run_child([sys.executable,'-c','raise SystemExit(4)'],tmp_path,wall=2)
    for fmt in ['mp4','mp3']:
        opts=options(tmp_path,fmt)
        assert opts['proxy']=='' and opts['noplaylist'] and opts['max_filesize']==150*1024*1024
    assert media_filter({'is_live':True},incomplete=False)
    assert media_filter({'duration':1801},incomplete=False)
    assert media_filter({'_type':'playlist'},incomplete=False)
    assert media_filter({'duration':4},incomplete=False) is None
    with pytest.raises(ValueError): validate_output(tmp_path,'mp4')
    (tmp_path/'media.mp4').symlink_to('/etc/passwd')
    with pytest.raises(ValueError): validate_output(tmp_path,'mp4')
