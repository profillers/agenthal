"""Private, read-only mobility feed. No network, jobs or scheduler access."""
import json
import os
import re
import stat
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from zoneinfo import ZoneInfo

from flask import jsonify, render_template, request

MAX_FEED_BYTES = 512 * 1024
MAX_ITEMS = 100


def _text(value, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('Geçersiz metin')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Geçersiz metin kodlaması') from exc
    return value


def _iso(value, nullable=False, allow_date=False):
    if nullable and value is None:
        return None
    value = _text(value, 64)
    if allow_date and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        date.fromisoformat(value)
    else:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})', value):
            raise ValueError('Saat dilimli ISO zaman gerekli')
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ValueError('Saat dilimi gerekli')
    return value


def _source_url(value):
    value = _text(value, 2048)
    if '\\' in value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
        raise ValueError('Güvensiz kaynak adresi')
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or '').encode('idna').decode('ascii')
        labels = host.split('.')
        if (parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None
                or parsed.port not in (None, 443) or len(host) > 253 or len(labels) < 2
                or not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]*', labels[-1])
                or any(not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', part) for part in labels)):
            raise ValueError('Güvensiz kaynak adresi')
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Geçersiz kaynak adresi') from exc
    return value


def validate_feed(data):
    """Validate the shared publisher schema, discarding unknown fields.

    URLs are checked syntactically only: this module never resolves or fetches
    sources. Evidence levels are publisher assertions, not inferred from domains.
    """
    if not isinstance(data, dict) or data.get('status') not in ('ready', 'partial', 'unavailable'):
        raise ValueError('Geçersiz durum')
    result = {'checked_at': _iso(data.get('checked_at')),
              'last_success_at': _iso(data.get('last_success_at'), nullable=True),
              'status': data['status'], 'schedule_text_tr': _text(data.get('schedule_text_tr')),
              'availability_note_tr': _text(data.get('availability_note_tr')), 'items': [], 'coverage': []}
    items, coverage = data.get('items'), data.get('coverage')
    if not isinstance(items, list) or len(items) > MAX_ITEMS or not isinstance(coverage, list) or len(coverage) > 100:
        raise ValueError('Kayıt sınırı aşıldı veya geçersiz liste')
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Geçersiz haber')
        ident = _text(item.get('id'), 128)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', ident) or ident in seen:
            raise ValueError('Geçersiz veya yinelenen kimlik')
        seen.add(ident)
        if (item.get('category') not in ('cop31', 'ev', 'otv') or type(item.get('priority')) is not bool
                or item.get('verification') not in ('official', 'reported', 'commentary')):
            raise ValueError('Geçersiz haber sınıfı')
        result['items'].append({
            'id': ident, 'category': item['category'], 'title_tr': _text(item.get('title_tr'), 300),
            'summary_tr': _text(item.get('summary_tr')), 'published_at': _iso(item.get('published_at'), nullable=True, allow_date=True),
            'checked_at': _iso(item.get('checked_at')), 'source_name': _text(item.get('source_name'), 200),
            'url': _source_url(item.get('url')), 'priority': item['priority'],
            'verification': item['verification'], 'importance_tr': _text(item.get('importance_tr'))})
    for entry in coverage:
        if not isinstance(entry, dict) or entry.get('status') not in ('ok', 'partial', 'unavailable'):
            raise ValueError('Geçersiz kaynak durumu')
        result['coverage'].append({'source': _text(entry.get('source'), 200), 'url': _source_url(entry.get('url')),
                                   'status': entry['status'], 'note_tr': _text(entry.get('note_tr'))})
    return result


def _reject_constant(value):
    raise ValueError('Geçersiz JSON sabiti')


def _load_feed(app):
    try:
        descriptor = os.open(Path(app.config['MOBILITY_DATA_FILE']), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(descriptor, 'rb') as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError('Düzenli veri dosyası gerekli')
            raw = stream.read(MAX_FEED_BYTES + 1)
        if len(raw) > MAX_FEED_BYTES:
            raise ValueError('Veri sınırı aşıldı')
        return validate_feed(json.loads(raw, parse_constant=_reject_constant))
    except (OSError, ValueError, TypeError, RecursionError):
        return _unavailable()


def _unavailable():
    return {'checked_at': datetime.now(timezone.utc).isoformat(), 'last_success_at': None,
            'status': 'unavailable', 'schedule_text_tr': 'Kontrol takvimi henüz doğrulanmadı.',
            'availability_note_tr': 'Veri dosyası okunamadı veya doğrulanamadı. Gösterilen deneme zamanı yerel dosya okuma zamanıdır; haber kaynaklarının kontrol edildiği anlamına gelmez. Bu durum yeni haber olmadığı anlamına gelmez.',
            'items': [], 'coverage': []}


def human_time(value):
    if value is None:
        return 'Henüz doğrulanmadı'
    if len(value) == 10:
        return date.fromisoformat(value).strftime('%d.%m.%Y')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    try:
        return parsed.astimezone(ZoneInfo('Europe/Istanbul')).strftime('%d.%m.%Y %H:%M')
    except (ValueError, OverflowError):
        return value


def freshness(value, now=None):
    if value is None:
        return True, 'Henüz başarılı kontrol yok.'
    now = now or datetime.now(timezone.utc)
    seconds = (now - datetime.fromisoformat(value.replace('Z', '+00:00'))).total_seconds()
    if seconds < 0:
        return True, 'Son başarılı kontrol zamanı gelecekte; zaman bilgisini doğrulayın.'
    hours, minutes = divmod(int(seconds // 60), 60)
    return seconds > 4 * 3600, f'Son başarılı kontrolden beri {hours} saat {minutes} dakika geçti.'


def register_mobility(app, authorized):
    app.config.setdefault('MOBILITY_DATA_FILE', os.environ.get('MOBILITY_DATA_FILE', '/opt/agenthal/content/mobility.json'))

    @app.get('/mobilite/')
    def mobility_page():
        authenticated = bool(authorized())
        feed = _load_feed(app) if authenticated else None
        topic = request.args.get('konu', '')
        if topic not in ('cop31', 'ev', 'otv'):
            topic = ''
        items = []
        stale, age_text = True, ''
        if feed:
            # Stable grouping keeps publisher chronology within each priority band.
            items = sorted(feed['items'], key=lambda item: (
                item['source_name'].casefold() != 'dolubatarya', not item['priority']))
            items = [item for item in items if not topic or item['category'] == topic]
            stale, age_text = freshness(feed['last_success_at'])
        return render_template('mobility.html', authenticated=authenticated, feed=feed,
                               items=items, topic=topic, human_time=human_time,
                               stale=stale, age_text=age_text)

    @app.get('/api/mobility')
    @app.protect
    def mobility_api():
        return jsonify(_load_feed(app))
