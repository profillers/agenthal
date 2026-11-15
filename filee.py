"""Authenticated Filee web adapter; native execution is delegated to a sandbox."""
import os
from pathlib import Path
import re
import secrets

from flask import jsonify, make_response, render_template, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from filee_worker import FileeJobs

MIMES = {'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp', 'pdf': 'application/pdf', 'mp3': 'audio/mpeg'}

OWNER_COOKIE = 'agenthal_filee_owner'


def owner():
    value = request.cookies.get(OWNER_COOKIE, '')
    return value if re.fullmatch(r'[0-9a-f]{64}', value) else None


def register_filee(app, authorized):
    app.config.setdefault('FILEE_RUNNER', os.environ.get('FILEE_RUNNER', '/usr/local/libexec/agenthal-filee'))
    app.config.setdefault('FILEE_DATA_DIR', os.environ.get('FILEE_DATA_DIR', str(Path(app.config['DATA_DIR']) / 'filee')))
    manager = FileeJobs(app.config['FILEE_DATA_DIR'], lambda: app.config['FILEE_RUNNER'])
    app.extensions['filee'] = manager

    @app.post('/api/filee/jobs')
    @app.protect
    def filee_submit():
        request.max_content_length = 20 * 1024 * 1024 + 65536
        request.max_form_memory_size = 65536
        request.max_form_parts = 4
        if not owner():
            return jsonify(error='Önce dönüştürme sayfasını açın.'), 403
        try:
            with manager.admission():
                if (set(request.files) != {'file'} or set(request.form) != {'target'}
                        or len(request.files.getlist('file')) != 1 or len(request.form.getlist('target')) != 1):
                    raise ValueError()
                ident = manager.submit(owner(), request.files['file'], request.form['target'])
        except RequestEntityTooLarge:
            return jsonify(error='Dosya çok büyük. En fazla 20 MiB yükleyin.'), 413
        except OverflowError:
            return jsonify(error='Dönüştürme kuyruğu dolu. Daha sonra tekrar deneyin.'), 429, {'Retry-After': '60'}
        except (RuntimeError, OSError):
            return jsonify(error='Dönüştürme hizmeti şu anda kullanılamıyor.'), 503
        except (ValueError, KeyError):
            return jsonify(error='Dosya veya hedef biçim geçersiz.'), 400
        return jsonify(id=ident, status='queued'), 202

    @app.get('/api/filee/jobs/<ident>')
    @app.protect
    def filee_status(ident):
        record = manager.get(ident, owner())
        return jsonify(record) if record else (jsonify(error='İş bulunamadı veya süresi doldu.'), 404)

    @app.get('/api/filee/download/<ident>')
    @app.protect
    def filee_download(ident):
        with manager.lock:
            record = manager.get(ident, owner())
            if not record:
                return jsonify(error='Dosya bulunamadı veya süresi doldu.'), 404
            if record['status'] != 'ready':
                return jsonify(error='Dosya henüz hazır değil.'), 409
            try:
                stream = manager.open_output(ident)
            except (OSError, ValueError):
                return jsonify(error='Dosya doğrulanamadı.'), 410
            return send_file(stream, as_attachment=True,
                             download_name='AgentHAL.' + record['target'], mimetype=MIMES[record['target']], conditional=False)

    @app.get('/dosya-donustur/')
    def filee_page():
        authenticated = authorized()
        response = make_response(render_template('filee.html', authenticated=authenticated))
        if authenticated and not owner():
            response.set_cookie(OWNER_COOKIE, secrets.token_hex(32), httponly=True,
                                secure=request.is_secure, samesite='Strict', path='/')
        return response
