"""Read-only private One Piece feed; no network or scheduled work.

The publisher may import validate_feed before atomically replacing its JSON file.
"""
import json
import os
import re
import io
import stat
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from flask import abort, jsonify, make_response, render_template, send_file

MAX_FEED_BYTES = 256 * 1024
MAX_MEDIA_BYTES = 8 * 1024 * 1024
MEDIA_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,119}\.(?:jpg|png|webp)\Z')
SOURCE_HOSTS = ('viz.com', 'mangaplus.shueisha.co.jp', 'one-piece.com', 'shonenjump.com', 'shueisha.co.jp')


def _source_url(value):
    value = _text(value, 2048)
    if any(ord(char) <= 32 or ord(char) == 127 for char in value) or '\\' in value:
        raise ValueError('Geçersiz kaynak adresi')
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None
                or parsed.port not in (None, 443)
                or not any(host == base or host.endswith('.' + base) for base in SOURCE_HOSTS)):
            raise ValueError('Kaynak adresine izin verilmiyor')
    except ValueError as exc:
        raise ValueError('Geçersiz kaynak adresi') from exc
    return value


def _image_url(value):
    value = _text(value, 256)
    prefix = '/one-piece/media/'
    if not value.startswith(prefix) or not MEDIA_NAME.fullmatch(value[len(prefix):]):
        raise ValueError('Görsel yerel ve güvenli olmalı')
    return value


def _iso(value, nullable=False, allow_date=False):
    if value is None and nullable:
        return None
    if allow_date and isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        from datetime import date
        date.fromisoformat(value)
        return value
    if not isinstance(value, str) or len(value) > 64 or 'T' not in value:
        raise ValueError('Geçersiz zaman bilgisi')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('Saat dilimi gerekli')
    except (ValueError, OverflowError) as exc:
        raise ValueError('Geçersiz zaman bilgisi') from exc
    return value


def _text(value, limit=4000):
    if not isinstance(value, str) or len(value) > limit or not value.strip():
        raise ValueError('Geçersiz metin')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Geçersiz metin kodlaması') from exc
    return value


def validate_feed(data):
    """Return only validated schema fields; raise ValueError for invalid data."""
    if not isinstance(data, dict) or data.get('status') not in ('ready', 'unavailable', 'partial'):
        raise ValueError('Geçersiz durum')
    result = {
        'checked_at': _iso(data.get('checked_at'), nullable=data['status'] == 'unavailable'),
        'status': data['status'],
        'schedule_text_tr': _text(data.get('schedule_text_tr')),
        'availability_note_tr': _text(data.get('availability_note_tr')),
        'verified_chapter': None, 'images': [],
    }
    if 'last_error_tr' in data:
        result['last_error_tr'] = _text(data['last_error_tr'])
    if 'content_verified_at' in data:
        result['content_verified_at'] = _iso(data['content_verified_at'])
    chapter = data.get('verified_chapter')
    if chapter is not None:
        if not isinstance(chapter, dict) or type(chapter.get('number')) is not int or chapter['number'] <= 0:
            raise ValueError('Geçersiz bölüm')
        summary = chapter.get('summary_tr')
        sources = chapter.get('sources')
        if not isinstance(summary, list) or len(summary) > 20 or not isinstance(sources, list) or not 1 <= len(sources) <= 30:
            raise ValueError('Geçersiz özet veya kaynak')
        result['verified_chapter'] = {
            'number': chapter['number'], 'title': _text(chapter.get('title')),
            'title_tr': _text(chapter.get('title_tr')),
            'published_at': _iso(chapter.get('published_at'), nullable=True, allow_date=True),
            'summary_tr': [_text(text) for text in summary],
            'sources': [{'label': _text(source.get('label')), 'url': _source_url(source.get('url')),
                         'checked_at': _iso(source.get('checked_at'))} for source in sources if isinstance(source, dict)],
        }
        if 'summary_scope_tr' in chapter:
            result['verified_chapter']['summary_scope_tr'] = _text(chapter['summary_scope_tr'])
        if len(result['verified_chapter']['sources']) != len(sources):
            raise ValueError('Geçersiz kaynak')
    images = data.get('images')
    if not isinstance(images, list) or len(images) > 20:
        raise ValueError('Geçersiz görseller')
    for image in images:
        if not isinstance(image, dict):
            raise ValueError('Geçersiz görsel')
        result['images'].append({'url': _image_url(image.get('url')),
                                 'source_url': _source_url(image.get('source_url')),
                                 'caption_tr': _text(image.get('caption_tr')), 'credit': _text(image.get('credit'))})
    return result


def _unavailable():
    return {'checked_at': None, 'status': 'unavailable',
            'schedule_text_tr': 'Kontrol takvimi henüz doğrulanmadı.',
            'availability_note_tr': 'Doğrulanmış veri şu anda okunamıyor. Son bölüm veya yeni içerik hakkında çıkarım yapılmaz.',
            'verified_chapter': None, 'images': [],
            'last_error_tr': 'Veri dosyası bulunamadı veya güvenli biçimde doğrulanamadı.'}


def _load_feed(app):
    path = Path(app.config['ONEPIECE_DATA_FILE'])
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_FEED_BYTES + 1)
        if len(raw) > MAX_FEED_BYTES:
            raise ValueError('Veri sınırı aşıldı')
        return validate_feed(json.loads(raw))
    except (OSError, ValueError, TypeError, RecursionError):
        return _unavailable()


def _human_time(value):
    if value is None:
        return 'Henüz doğrulanmadı'
    if len(value) == 10:
        from datetime import date
        return date.fromisoformat(value).strftime('%d.%m.%Y')
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(ZoneInfo('Europe/Istanbul')).strftime('%d.%m.%Y %H:%M')


def register_onepiece(app, authorized):
    app.config.setdefault('ONEPIECE_DATA_FILE', os.environ.get('ONEPIECE_DATA_FILE', '/opt/agenthal/content/onepiece.json'))

    def private(response):
        response = make_response(response)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/one-piece/')
    def onepiece_page():
        authenticated = bool(authorized())
        return private(render_template('onepiece.html', authenticated=authenticated,
                       feed=_load_feed(app) if authenticated else None, human_time=_human_time))

    @app.get('/api/onepiece')
    def onepiece_api():
        if not authorized():
            return private((jsonify(error='Önce giriş yapın.'), 401))
        return private(jsonify(_load_feed(app)))

    @app.get('/one-piece/media/<path:filename>')
    def onepiece_media(filename):
        if not authorized():
            return private((jsonify(error='Önce giriş yapın.'), 401))
        if not MEDIA_NAME.fullmatch(filename):
            abort(404)
        root = Path(app.config.get('ONEPIECE_MEDIA_DIR', Path(app.config['ONEPIECE_DATA_FILE']).parent / 'media'))
        try:
            descriptor = os.open(root / filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_MEDIA_BYTES:
                    abort(404)
                content = stream.read(MAX_MEDIA_BYTES + 1)
            if len(content) > MAX_MEDIA_BYTES:
                abort(404)
        except OSError:
            abort(404)
        mimetype = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}[filename.rsplit('.', 1)[1]]
        return private(send_file(io.BytesIO(content), mimetype=mimetype, conditional=False))
