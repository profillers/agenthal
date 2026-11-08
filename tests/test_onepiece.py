"""One Piece özel izleme: yalnızca sentetik bölüm verileri kullanılır."""
import importlib.util
import json
from pathlib import Path

import pytest
from flask import Flask, request

ROOT = Path(__file__).resolve().parents[1]

AUTH = {'X-Test-Auth': 'yes'}


def synthetic_feed():
    return {
        'checked_at': '2026-11-08T09:30:00Z', 'status': 'ready',
        'schedule_text_tr': 'Her saat başı kontrol edilir.',
        'availability_note_tr': 'Yalnızca sentetik test verisidir.',
        'verified_chapter': {
            'number': 1, 'title': 'SYNTHETIC TEST CHAPTER', 'title_tr': 'Sentetik test bölümü',
            'published_at': '2026-11-07T09:00:00Z',
            'summary_tr': ['<script>alert(1)</script> Bu gerçek bir bölüm değildir.'],
            'sources': [{'label': 'Test kaynağı', 'url': 'https://www.viz.com/shonenjump/chapters/one-piece',
                         'checked_at': '2026-11-08T09:30:00Z'}]},
        'images': [{'url': '/one-piece/media/test-cover.webp',
                    'source_url': 'https://one-piece.com/', 'caption_tr': 'Sentetik test görseli', 'credit': 'Test'}]
    }


def save_feed(directory, feed):
    (directory / 'onepiece.json').write_text(json.dumps(feed), encoding='utf-8')


def test_eksik_bozuk_ve_buyuk_dosya_durumu_durustce_bildirir(site):
    client, directory = site
    for content in (None, '{broken', 'x' * (256 * 1024 + 1), '[]', '{}'):
        if content is not None:
            (directory / 'onepiece.json').write_text(content)
        response = client.get('/api/onepiece', headers=AUTH)
        assert response.status_code == 200
        data = response.get_json()
        assert data['status'] == 'unavailable'
        assert data['verified_chapter'] is None
        assert data['checked_at'] is None
        assert data['images'] == []
        assert data['availability_note_tr']


def test_sentetik_dogrulanmis_bolum_sunucuda_guvenle_gosterilir(site):
    client, directory = site
    feed = synthetic_feed()
    save_feed(directory, feed)
    response = client.get('/api/onepiece', headers=AUTH)
    assert response.get_json() == feed
    assert response.headers['Cache-Control'] == 'no-store'
    html = client.get('/one-piece/', headers=AUTH).get_data(as_text=True)
    for part in ('Sentetik test bölümü', '<details', '<summary', '08.11.2026 12:30', 'Europe/Istanbul',
                 'rel="noopener noreferrer"', '/one-piece/media/test-cover.webp', 'Doğrulanmamış sızıntılar',
                 '&lt;script&gt;', 'Resmî'):
        assert part in html
    assert '<script>alert(1)</script>' not in html
    assert '<details open' not in html
    assert 'style=' not in html
    assert 'id="login-form"' not in html
    feed['availability_note_tr'] = 'İkinci okuma'
    save_feed(directory, feed)
    assert client.get('/api/onepiece', headers=AUTH).get_json()['availability_note_tr'] == 'İkinci okuma'

@pytest.mark.parametrize('url', [
    'http://viz.com/chapter', 'https://viz.com.evil.test/', 'https://evil.test/',
    'javascript:alert(1)', '//viz.com/chapter', 'https://viz.com@evil.test/',
    'https://user@viz.com/', 'https://viz.com:8443/', 'https://viz.com/\nattack',
])
def test_zararli_kaynak_baglantilari_reddedilir(site, url):
    client, directory = site
    feed = synthetic_feed()
    feed['verified_chapter']['sources'][0]['url'] = url
    save_feed(directory, feed)
    assert client.get('/api/onepiece', headers=AUTH).get_json()['status'] == 'unavailable'


@pytest.mark.parametrize('url', ['https://evil.test/a.jpg', '//evil.test/a.jpg', '/one-piece/media/../a.jpg', '/one-piece/media/a.svg', '/one-piece/media/a.jpg?x=1'])
def test_yerel_olmayan_veya_guvensiz_gorseller_reddedilir(site, url):
    client, directory = site
    feed = synthetic_feed()
    feed['images'][0]['url'] = url
    save_feed(directory, feed)
    assert client.get('/api/onepiece', headers=AUTH).get_json()['status'] == 'unavailable'


def test_icerik_dogrulama_zamani_ayrica_gosterilir_ve_validator_disari_aciktir(site):
    client, directory = site
    feed = synthetic_feed()
    feed['status'] = 'partial'
    feed['content_verified_at'] = '2026-11-07T09:00:00Z'
    save_feed(directory, feed)
    data = client.get('/api/onepiece', headers=AUTH).get_json()
    assert data['content_verified_at'] == feed['content_verified_at']
    html = client.get('/one-piece/', headers=AUTH).get_data(as_text=True)
    assert 'İçerik doğrulaması' in html and '07.11.2026 12:00' in html
    spec = importlib.util.spec_from_file_location('validator', ROOT / 'onepiece.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.validate_feed(feed) == feed
    feed['content_verified_at'] = 'not-a-date'
    with pytest.raises(ValueError):
        module.validate_feed(feed)


def test_medya_yetkili_sinirli_ve_guvenli_basename_ile_servis_edilir(site):
    client, directory = site
    media = directory / 'media'
    media.mkdir()
    image = b'RIFF\x00\x00\x00\x00WEBPsynthetic-test-only'
    (media / 'cover.webp').write_bytes(image)
    response = client.get('/one-piece/media/cover.webp', headers=AUTH)
    assert response.status_code == 200
    assert response.data == image
    assert response.mimetype == 'image/webp'
    assert response.headers['Cache-Control'] == 'no-store'
    (directory / 'secret.jpg').write_bytes(b'private')
    (media / 'symlink.jpg').symlink_to(directory / 'secret.jpg')
    (media / 'huge.png').write_bytes(b'x' * (8 * 1024 * 1024 + 1))
    for filename in ('../secret.jpg', '%2e%2e%2fsecret.jpg', 'cover.svg', 'symlink.jpg', 'huge.png', 'missing.png', 'sub/cover.webp'):
        assert client.get('/one-piece/media/' + filename, headers=AUTH).status_code == 404
    assert client.post('/api/onepiece', headers=AUTH).status_code == 405


@pytest.mark.parametrize('field,value', [
    ('status', 'invented'), ('checked_at', None), ('checked_at', 'not-a-date'),
    ('availability_note_tr', 123), ('availability_note_tr', '\ud800'),
    ('images', {}), ('verified_chapter', {'number': True}),
])
def test_gecersiz_sema_guvenle_kullanilamaz_durumuna_doner(site, field, value):
    client, directory = site
    feed = synthetic_feed()
    feed[field] = value
    save_feed(directory, feed)
    assert client.get('/api/onepiece', headers=AUTH).get_json()['status'] == 'unavailable'
    assert client.get('/one-piece/', headers=AUTH).status_code == 200


def test_summary_scope_is_preserved_and_visible(site):
    client, directory = site
    feed = synthetic_feed()
    feed['verified_chapter']['summary_scope_tr'] = 'Yalnız ilk dokuz okuyucu sayfası; finali kapsamaz.'
    save_feed(directory, feed)
    result = client.get('/api/onepiece', headers=AUTH).get_json()
    assert result['verified_chapter'].get('summary_scope_tr') == feed['verified_chapter']['summary_scope_tr']
    html = client.get('/one-piece/', headers=AUTH).get_data(as_text=True)
    assert feed['verified_chapter']['summary_scope_tr'] in html


def test_date_only_publication_is_not_given_an_invented_hour(site):
    client, directory = site
    feed = synthetic_feed()
    feed['verified_chapter']['published_at'] = '2026-11-08'
    save_feed(directory, feed)
    data = client.get('/api/onepiece', headers=AUTH).get_json()
    assert data['verified_chapter'] is not None
    assert data['verified_chapter']['published_at'] == '2026-11-08'
    html = client.get('/one-piece/', headers=AUTH).get_data(as_text=True)
    assert '>08.11.2026</time>' in html


@pytest.fixture
def site(tmp_path):
    spec = importlib.util.spec_from_file_location('onepiece', ROOT / 'onepiece.py')
    assert spec is not None and (ROOT / 'onepiece.py').exists(), 'One Piece modülü henüz uygulanmadı'
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = Flask(__name__, template_folder=str(ROOT / 'templates'), static_folder=str(ROOT / 'static'))
    app.config.update(TESTING=True, ONEPIECE_DATA_FILE=str(tmp_path / 'onepiece.json'))
    module.register_onepiece(app, lambda: request.headers.get('X-Test-Auth') == 'yes')
    return app.test_client(), tmp_path


def test_yetkisiz_sayfa_giris_gosterir_api_ve_medya_kapalidir(site):
    client, _ = site
    page = client.get('/one-piece/')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    for part in ('id="login-form"', 'data-next="/one-piece/"', 'id="key"', 'id="result"', 'id="status"', 'id="download"', '/static/app.js'):
        assert part in html
    assert 'verified_chapter' not in html
    assert client.get('/api/onepiece').status_code == 401
    assert client.get('/one-piece/media/cover.jpg').status_code == 401
