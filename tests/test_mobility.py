"""Mobilite için yalnızca sentetik haber verileri."""
import json
from pathlib import Path

import pytest
from test_auth import factory, TOKEN


def sample():
    return {'checked_at': '2026-11-09T10:00:00Z', 'last_success_at': '2026-11-08T08:00:00Z',
            'status': 'partial', 'schedule_text_tr': 'Her 2 saatte bir kontrol.',
            'availability_note_tr': 'Bir kaynak okunamadı; önceki kayıtlar korunuyor.',
            'items': [{'id': 'synthetic-ev', 'category': 'ev', 'title_tr': 'Sentetik elektrikli haber',
                       'summary_tr': '<script>alert(1)</script> Sentetik kısa özet.',
                       'published_at': '2026-11-08', 'checked_at': '2026-11-08T08:00:00Z',
                       'source_name': 'Dolubatarya', 'url': 'https://www.dolubatarya.com/test',
                       'priority': True, 'verification': 'reported', 'importance_tr': 'Sentetik önem.'}],
            'coverage': [{'source': 'Test kaynağı', 'url': 'https://example.com/',
                          'status': 'unavailable', 'note_tr': 'Kaynak okunamadı.'}]}


@pytest.fixture
def site(tmp_path, monkeypatch):
    app = factory(tmp_path, monkeypatch)
    app.config['MOBILITY_DATA_FILE'] = str(tmp_path / 'mobility.json')
    # Legacy validation/security coverage is opt-in only on this test app.
    from mobility import register_mobility
    protected_probe = app.protect(lambda: True)
    register_mobility(app, lambda: protected_probe() is True)
    try:
        yield app.test_client(), tmp_path, app
    finally:
        app.extensions['jobs'].close()


def login(client):
    client.post('/login', json={'key': TOKEN}, headers={'X-AgentHAL': '1', 'Origin': 'http://localhost'})


def save(directory, data):
    (directory / 'mobility.json').write_text(json.dumps(data), encoding='utf-8')


def test_validated_feed_reread_and_unknown_fields_removed(site):
    client, directory, _ = site
    login(client)
    data = sample()
    save(directory, data)
    assert client.get('/api/mobility').get_json() == data
    data['availability_note_tr'] = 'Yeni kontrol'
    data['private'] = 'never expose'
    data['items'][0]['private'] = 'never expose'
    save(directory, data)
    result = client.get('/api/mobility').get_json()
    assert result['availability_note_tr'] == 'Yeni kontrol'
    assert 'private' not in result and 'private' not in result['items'][0]


@pytest.mark.parametrize('url', [
    'http://example.com/', '//example.com/', 'javascript:alert(1)',
    'https://user@example.com/', 'https://user:pass@example.com/',
    'https://example.com:8443/', 'https://127.0.0.1/', 'https://[::1]/',
    'https://2130706433/', 'https://127.1/', 'https://0x7f000001/',
    'https://localhost/', 'https://example.com/\\nattack', 'https://example.com/\\\\attack',
])
def test_unsafe_links_rejected_in_items_and_coverage(site, url):
    client, directory, _ = site
    login(client)
    for target in ('items', 'coverage'):
        data = sample()
        data[target][0]['url'] = url
        save(directory, data)
        assert client.get('/api/mobility').get_json()['status'] == 'unavailable'


@pytest.mark.parametrize('field,value', [
    ('checked_at', None), ('checked_at', '2026-11-09T10:00:00'),
    ('checked_at', 'not a date'), ('last_success_at', '2026-11-09'),
    ('status', []), ('status', 'fake'), ('items', {}), ('coverage', [None]),
    ('availability_note_tr', '\ud800'), ('schedule_text_tr', 'x' * 2001),
])
def test_invalid_root_schema_unavailable(site, field, value):
    client, directory, _ = site
    login(client)
    data = sample()
    data[field] = value
    save(directory, data)
    assert client.get('/api/mobility').get_json()['status'] == 'unavailable'


@pytest.mark.parametrize('field,value', [
    ('id', '../escape'), ('id', ''), ('category', []), ('category', 'bad'),
    ('priority', 1), ('verification', 'law'), ('verification', {}),
    ('summary_tr', 'x' * 2001), ('published_at', '2026-02-30'),
    ('published_at', '2026-11-09T12:00:00'), ('checked_at', None),
])
def test_invalid_item_schema_unavailable(site, field, value):
    client, directory, _ = site
    login(client)
    data = sample()
    data['items'][0][field] = value
    save(directory, data)
    assert client.get('/api/mobility').get_json()['status'] == 'unavailable'


def test_bounded_reads_collections_and_duplicates(site):
    client, directory, _ = site
    login(client)
    path = directory / 'mobility.json'
    for raw in ('{broken', '[]', 'x' * (512 * 1024 + 1), '{"items": NaN}', '[' * 2000):
        path.write_text(raw)
        assert client.get('/api/mobility').get_json()['status'] == 'unavailable'
    for key, count in (('items', 101), ('coverage', 101), ('items', 2)):
        data = sample()
        data[key] *= count
        save(directory, data)
        assert client.get('/api/mobility').get_json()['status'] == 'unavailable'
    from mobility import MAX_FEED_BYTES, validate_feed
    assert MAX_FEED_BYTES == 512 * 1024
    data = sample()
    data['last_success_at'] = None
    data['items'][0]['published_at'] = None
    assert validate_feed(data) == data
    with pytest.raises(ValueError):
        validate_feed([])


def test_turkish_news_interface_filters_evidence_and_escaped_content(site):
    client, directory, _ = site
    login(client)
    data = sample()
    for category, verification in (('cop31', 'official'), ('otv', 'commentary')):
        item = dict(data['items'][0], id='test-' + category, category=category,
                    title_tr='Sentetik ' + category, source_name='Başka kaynak',
                    priority=False, verification=verification)
        data['items'].append(item)
    save(directory, data)
    html = client.get('/mobilite/').get_data(as_text=True)
    for text in ('COP31 &amp; Elektrikli Gündem', 'Son kontrol denemesi', 'Son başarılı kontrol',
                 '09.11.2026 13:00', '08.11.2026 11:00', 'Europe/Istanbul',
                 'Kaynak kapsamı', 'Kaynak okunamadı.', 'Kısmen doğrulandı', 'Dolubatarya',
                 'Resmî kaynak', 'Haber aktarımı', 'Yorum / analiz', 'Vergi mevzuatı',
                 '&lt;script&gt;', 'rel="noopener noreferrer"', '/static/mobility.css',
                 'Son başarılı kontrolden beri', 'id="news-list"', '08.11.2026</time>'):
        assert text in html
    assert '<script>alert(1)</script>' not in html
    assert html.index('Sentetik elektrikli haber') < html.index('Sentetik cop31')
    filtered = client.get('/mobilite/?konu=otv').get_data(as_text=True)
    assert 'Sentetik otv' in filtered and 'Sentetik elektrikli haber' not in filtered
    assert 'aria-current="page"' in filtered
    assert 'Sentetik elektrikli haber' in client.get('/mobilite/?konu=bad').get_data(as_text=True)
    data['items'] = []
    data['last_success_at'] = None
    save(directory, data)
    empty = client.get('/mobilite/').get_data(as_text=True)
    assert 'Henüz başarılı kontrol yok' in empty
    assert 'yeni haber olmadığı anlamına gelmez' in empty


def test_age_and_stale_information_is_based_on_success_not_attempt():
    from datetime import datetime, timezone
    from mobility import freshness
    now = datetime(2026, 11, 9, 12, tzinfo=timezone.utc)
    assert freshness('2026-11-09T11:00:00Z', now=now) == (False, 'Son başarılı kontrolden beri 1 saat 0 dakika geçti.')
    assert freshness('2026-11-09T05:00:00Z', now=now)[0] is True
    assert freshness(None, now=now) == (True, 'Henüz başarılı kontrol yok.')
    assert 'gelecekte' in freshness('2026-11-10T11:00:00Z', now=now)[1]


def test_missing_corrupt_file_is_honest_and_private_file_types_are_not_read(site):
    client, directory, _ = site
    login(client)
    path = directory / 'mobility.json'
    other = directory / 'secret.json'
    save(directory, sample())
    other.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(other)
    assert client.get('/api/mobility').get_json()['status'] == 'unavailable'
    path.unlink()
    import os
    os.mkfifo(path)
    assert client.get('/api/mobility').get_json()['status'] == 'unavailable'
    path.unlink()
    result = client.get('/api/mobility').get_json()
    assert result['last_success_at'] is None and result['items'] == []
    assert 'yerel dosya okuma' in result['availability_note_tr']


def test_legacy_private_readonly_routes_not_in_published_catalog(site):
    client, _, app = site
    assert client.get('/api/mobility').status_code == 401
    html = client.get('/mobilite/').get_data(as_text=True)
    for text in ('id="login-form"', 'data-next="/mobilite/"', '/static/app.js', 'id="status"', 'id="download"'):
        assert text in html
    assert 'href="/mobilite/"' not in client.get('/').get_data(as_text=True)
    login(client)
    result = client.get('/api/mobility')
    assert result.status_code == 200
    assert result.get_json()['status'] == 'unavailable'
    assert result.headers['Cache-Control'] == 'no-store'
    assert client.get('/mobilite/').status_code == 200
    assert client.put('/api/mobility', json={}).status_code == 405
    assert 'mobility' not in str(app.extensions)
