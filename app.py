import hashlib
import hmac
import os
import json
from pathlib import Path
from functools import wraps
from flask import Flask, jsonify, request, redirect, make_response


def create_app(config=None):
    token = os.environ.get('SITE_TOKEN', '')
    if len(token) < 24 or len(set(token)) < 10:
        raise RuntimeError('SITE_TOKEN: en az 24 karakterli rastgele anahtar gerekli.')
    app = Flask(__name__)
    app.config.update(DATA_DIR=os.environ.get('DATA_DIR', '/var/lib/agenthal'), MAX_CONTENT_LENGTH=4096)
    app.config.update(config or {})
    cookie = hmac.new(token.encode(), b'AgentHAL cookie v1', hashlib.sha256).hexdigest()

    def authorized():
        return hmac.compare_digest(request.cookies.get('agenthal', '').encode('utf-8'), cookie.encode('utf-8'))

    def protect(fn):
        @wraps(fn)
        def wrapped(*a, **kw):
            if not authorized(): return jsonify(error='Önce giriş yapın.'), 401
            return fn(*a, **kw)
        return wrapped
    app.protect = protect

    def session_response(response):
        response.set_cookie('agenthal', cookie, httponly=True, secure=request.is_secure, samesite='Lax', max_age=86400, path='/')
        return response

    @app.before_request
    def csrf():
        if request.method == 'POST':
            filee_upload = (request.endpoint == 'filee_submit' and request.mimetype == 'multipart/form-data')
            if ((not request.is_json and not filee_upload) or request.headers.get('X-AgentHAL') != '1'
                or request.headers.get('Origin') != request.host_url.rstrip('/')
                or request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none')):
                return jsonify(error='Güvenlik doğrulaması başarısız.'), 403

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
            'X-Frame-Options':'DENY', 'Referrer-Policy':'no-referrer',
            'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    @app.get('/health')
    def health(): return jsonify(status='ok')

    @app.post('/login')
    def login():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('key'), str) or not hmac.compare_digest(data['key'].encode('utf-8'), token.encode('utf-8')):
            return jsonify(error='Erişim anahtarı geçersiz.'), 401
        return session_response(jsonify(ok=True))

    from flask import render_template

    def key_entry(destination):
        key = request.args.get('key')
        if key is None:
            return None
        response = redirect(destination, code=303)
        if hmac.compare_digest(key.encode('utf-8'), token.encode('utf-8')):
            return session_response(response)
        return response

    @app.get('/')
    def index():
        response = key_entry('/')
        if response is not None:
            return response
        catalog_path = Path(app.config.get('APP_CATALOG', Path(__file__).with_name('app_catalog.json')))
        from catalog import load_catalog
        try:
            apps = load_catalog(catalog_path)
        except (OSError, ValueError):
            return jsonify(error='Uygulama listesi şu anda yüklenemiyor. Lütfen daha sonra tekrar deneyin.'), 503
        return render_template('portal.html', apps=apps, authenticated=authorized())

    @app.get('/cepte/')
    def cepte():
        response = key_entry('/cepte/')
        if response is not None:
            return response
        return render_template('cepte.html', authenticated=authorized())

    from jobs import Jobs
    from security import validate_url
    from flask import send_file
    from worker import validate_output
    manager=Jobs(app.config['DATA_DIR'])
    app.extensions['jobs']=manager

    @app.post('/api/jobs')
    @protect
    def submit():
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or data.get('format') not in ('mp4','mp3'):
            return jsonify(error='MP4 veya MP3 seçin.'),400
        try:
            url=validate_url(data.get('url'))
            ident=manager.submit(url,data['format'])
        except ValueError as exc: return jsonify(error=str(exc)),400
        except OverflowError as exc: return jsonify(error=str(exc)),429
        return jsonify(id=ident,status='queued'),202

    @app.get('/api/jobs/<job_id>')
    @protect
    def job_status(job_id):
        record=manager.get(job_id)
        return jsonify(record) if record else (jsonify(error='İş bulunamadı veya süresi doldu.'),404)

    @app.get('/download/<job_id>')
    @protect
    def fetch(job_id):
        with manager.lock:
            record=manager.get(job_id)
            if not record: return jsonify(error='Dosya bulunamadı veya süresi doldu.'),404
            if record['status']!='ready': return jsonify(error='Dosya henüz hazır değil.'),409
            try: path=validate_output(manager.root/job_id,record['format'])
            except ValueError: return jsonify(error='Dosya doğrulanamadı.'),410
            return send_file(path,as_attachment=True,download_name='AgentHAL.'+record['format'],mimetype='video/mp4' if record['format']=='mp4' else 'audio/mpeg',conditional=False)

    from onepiece import register_onepiece
    register_onepiece(app, authorized)

    from mobility import register_mobility
    register_mobility(app, authorized)

    from sitewrap import register_sitewrap
    register_sitewrap(app, authorized)

    from filee import register_filee
    register_filee(app, authorized)

    return app
