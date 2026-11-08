import importlib.util
import os
from pathlib import Path
import runpy
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
import json


def test_wsgi_runtime(tmp_path):
    root=Path(__file__).resolve().parents[1]
    assert (root/'wsgi.py').is_file(), 'WSGI entry missing'
    cfg=runpy.run_path(str(root/'gunicorn.conf.py'))
    assert cfg['workers']==1 and cfg['threads']==8
    assert cfg['bind']=='127.0.0.1:8767' and cfg['accesslog'] is None
    assert cfg['worker_class']=='gthread' and cfg['preload_app'] is False
    env={**os.environ,'SITE_TOKEN':secrets.token_urlsafe(32),'DATA_DIR':str(tmp_path)}
    process=subprocess.Popen([sys.executable,'-m','gunicorn','-c','gunicorn.conf.py','wsgi:app'],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for _ in range(100):
            if process.poll() is not None: raise AssertionError(process.stderr.read().decode())
            try:
                with urllib.request.urlopen('http://127.0.0.1:8767/health',timeout=.3) as r:
                    assert json.load(r)=={'status':'ok'}
                    break
            except (OSError,ValueError): time.sleep(.05)
        else: raise AssertionError('gunicorn health unavailable')
    finally:
        process.terminate()
        process.communicate(timeout=10)
