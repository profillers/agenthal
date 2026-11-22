"""Yerel HTTP sunucusu ve manifest yalnızca sentetik test verisidir."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

import pytest

TOKEN = 'synthetic-prepper-test-key-1234567890'
BOOK_NAME = 'wikibooks_tr_all_maxi_2026-01'


def manifest():
    return {'upstream_repo': 'schematrix/HAS_Prepper_Disk', 'upstream_commit': 'a' * 40,
            'books': [{'id': 'wikibooks-tr', 'name': 'Sentetik Vikikitap', 'language': 'tr',
                       'book_name': BOOK_NAME, 'filename': BOOK_NAME + '.zim',
                       'size_bytes': 12345, 'sha256': 'b' * 64,
                       'source_url': 'https://download.kiwix.org/zim/wikibooks/' + BOOK_NAME + '.zim',
                       'license': 'Sentetik CC BY-SA'}]}


@pytest.fixture
def backend(site):
    app, client, directory = site
    state = {'requests': [], 'routes': {
        '/catalog/v2/entries': (200, 'application/atom+xml',
            ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><name>' + BOOK_NAME +
             '</name><title>Sentetik</title><link rel="alternate" type="text/html" href="/content/' + BOOK_NAME +
             '"/></entry></feed>').encode())}}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state['requests'].append(self.path)
            status, content_type, body = state['routes'].get(urlsplit(self.path).path,
                                                            (404, 'text/plain', b'missing'))
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            for key, value in state.get('headers', {}).get(urlsplit(self.path).path, {}).items():
                self.send_header(key, value)
            if status == 302:
                self.send_header('Location', '/secret-target')
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    app.config['PREPPER_KIWIX_BASE'] = 'http://127.0.0.1:' + str(server.server_port)
    (directory / 'library.json').write_text(json.dumps(manifest()), encoding='utf-8')
    login(client)
    yield state
    server.shutdown()
    thread.join(timeout=2)
    server.server_close()


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_TOKEN', TOKEN)
    from app import create_app
    app = create_app({'TESTING': True, 'DATA_DIR': str(tmp_path / 'jobs'),
                      'PREPPER_MANIFEST': str(tmp_path / 'library.json')})
    return app, app.test_client(), tmp_path


def login(client):
    response = client.post('/login', json={'key': TOKEN},
                           headers={'X-AgentHAL': '1', 'Origin': 'http://localhost'})
    assert response.status_code == 200


def test_catalog_exposes_working_prepper_without_removing_apps(site):
    app, client, directory = site
    data = json.loads((Path(__file__).resolve().parents[1] / 'app_catalog.json').read_text())
    by_id = {item['id']: item for item in data}
    assert {'cepte', 'uygulama-cevirici', 'dosya-donustur'} <= by_id.keys()
    assert not {'one-piece', 'mobilite'} & by_id.keys()
    assert by_id['hazirlik']['path'] == '/hazirlik/'
    assert 'href="/hazirlik/"' in client.get('/').get_data(as_text=True)
    assert client.get(by_id['hazirlik']['path']).status_code == 200


def test_deployment_sources_document_scope_and_loopback_policy():
    root = Path(__file__).resolve().parents[1]
    unit = (root / 'deployment/prepper/agenthal-prepper-library.service').read_text()
    assert '--address 127.0.0.1 --port 8788 --threads 2' in unit
    assert 'AF_NETLINK' in unit
    assert 'IPAddressDeny=any' in unit and 'IPAddressAllow=localhost' in unit
    assert 'UnsetEnvironment=SITE_TOKEN' in unit
    for name in ('wikibooks_tr_all_maxi_2026-09.zim', 'wikisource_tr_all_maxi_2026-10.zim',
                 'wikiquote_tr_all_maxi_2026-07.zim'):
        assert '/opt/agenthal/prepper-library/' + name in unit
    docs = (root / 'deployment/prepper/README.md').read_text()
    for term in ('PREPPER_MANIFEST', 'PREPPER_KIWIX_BASE', 'IIAB', '160 GB', 'AF_NETLINK',
                 'sha256', 'lisans', 'internet', 'hotspot'):
        assert term in docs
    notices = (root / 'THIRD_PARTY_NOTICES.md').read_text()
    assert 'Copyright (c) 2026 Burak Bozkurt' in notices
    assert 'c6c89434b51afa19d026a48dbef4ec7747c90d14' in notices


def test_anonymous_login_and_protected_routes(site):
    app, client, directory = site
    response = client.get('/hazirlik/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for part in ('HAS Hazırlık Kütüphanesi', 'id="login-form"', 'data-next="/hazirlik/"',
                 'id="result"', 'id="status"', 'id="download"', '/static/themes.js',
                 '/static/themes.css', 'data-theme-select'):
        assert part in html
    for url in ('/hazirlik/ara?kitap=private&q=secret', '/hazirlik/oku/private?entry=secret',
                '/api/prepper/library'):
        assert client.get(url).status_code == 401
    login(client)
    assert client.get('/hazirlik/').status_code == 503
    assert 'Kütüphane şu anda kullanılamıyor' in client.get('/hazirlik/').get_data(as_text=True)


def test_valid_manifest_and_backend_render_actual_catalog(site, backend):
    app, client, directory = site
    response = client.get('/hazirlik/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for part in ('Sentetik Vikikitap', '2026-01', 'Sentetik CC BY-SA', 'Arşivlerde ara',
                 'schematrix/HAS_Prepper_Disk', 'internet', '160 GB', 'Wi-Fi'):
        assert part in html
    assert '1 arşiv hazır' in html
    data = client.get('/api/prepper/library').get_json()
    assert data['books'][0]['id'] == 'wikibooks-tr'
    assert data['books'][0]['ready'] is True
    assert str(directory) not in json.dumps(data)
    backend['routes']['/catalog/v2/entries'] = (200, 'application/atom+xml', b'<feed/>')
    assert '1 arşiv hazır' not in client.get('/hazirlik/').get_data(as_text=True)
    assert client.get('/api/prepper/library').get_json()['books'][0]['ready'] is False


def test_search_queries_fixed_archive_and_renders_escaped_results(site, backend):
    app, client, directory = site
    backend['routes']['/search'] = (200, 'application/rss+xml', (
        '<rss><channel><item><title>&lt;img src=x onerror=alert(1)&gt; Türkçe</title>'
        '<link>/content/' + BOOK_NAME + '/A/Deneme</link>'
        '<description>Bir &lt;b&gt;arama&lt;/b&gt; sonucu</description></item>'
        '<item><title>Kötü</title><link>https://evil.test/</link></item></channel></rss>').encode())
    response = client.get('/hazirlik/ara', query_string={'kitap': 'wikibooks-tr', 'q': 'Türkçe & test'})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '&lt;img src=x onerror=alert(1)&gt; Türkçe' in html
    assert '<img src=x' not in html
    assert 'Bir arama sonucu' in html
    assert '&lt;b&gt;' not in html
    assert '/hazirlik/oku/wikibooks-tr?entry=A%2FDeneme' in html
    assert 'https://evil.test/' not in html
    query = parse_qs(urlsplit(next(p for p in backend['requests'] if p.startswith('/search?'))).query)
    assert query == {'books.name': [BOOK_NAME], 'pattern': ['Türkçe & test'],
                     'format': ['xml'], 'pageLength': ['20']}
    backend['requests'].clear()
    assert client.get('/hazirlik/ara?kitap=unknown&q=test').status_code == 404
    assert not backend['requests']
    for q in ('', ' ', 'x' * 201, '\x00', '\n'):
        assert client.get('/hazirlik/ara', query_string={'kitap': 'wikibooks-tr', 'q': q}).status_code == 400
    assert not backend['requests']


def test_prepper_assets_are_served_under_existing_csp(site, backend):
    app, client, directory = site
    from html.parser import HTMLParser

    class Assets(HTMLParser):
        def __init__(self):
            super().__init__()
            self.urls = []
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            assert 'style' not in attrs and not any(k.startswith('on') for k in attrs)
            if tag == 'script':
                assert attrs.get('src', '').startswith('/static/')
                self.urls.append(attrs['src'])
            if tag == 'link' and attrs.get('rel') == 'stylesheet':
                self.urls.append(attrs['href'])

    for url in ('/hazirlik/', '/hazirlik/ara?kitap=wikibooks-tr&q='):
        response = client.get(url)
        assert "script-src 'self'" in response.headers['Content-Security-Policy']
        parser = Assets()
        parser.feed(response.get_data(as_text=True))
        assert '/static/prepper.css' in parser.urls
        for asset in parser.urls:
            result = client.get(asset)
            assert result.status_code == 200, asset
    css = client.get('/static/prepper.css').get_data(as_text=True)
    for token in ('var(--surface)', 'var(--ink)', 'var(--accent)', 'focus-visible',
                  'min-height: 44px', 'pre-wrap', 'overflow-wrap', '@media'):
        assert token in css


def test_search_and_reader_keep_book_search_navigation(site, backend):
    app, client, directory = site
    backend['routes']['/search'] = (200, 'application/rss+xml', b'<rss><channel/></rss>')
    backend['routes']['/content/' + BOOK_NAME + '/Deneme'] = (200, 'text/html', b'<p>Text</p>')
    for url in ('/hazirlik/ara?kitap=wikibooks-tr&q=deneme',
                '/hazirlik/oku/wikibooks-tr?entry=Deneme'):
        html = client.get(url).get_data(as_text=True)
        assert 'action="/hazirlik/ara"' in html
        assert 'name="kitap" value="wikibooks-tr"' in html
        assert 'href="/hazirlik/"' in html
    assert 'value="deneme"' in client.get('/hazirlik/ara?kitap=wikibooks-tr&q=deneme').get_data(as_text=True)
    invalid = client.get('/hazirlik/ara?kitap=wikibooks-tr&q=')
    assert invalid.status_code == 400
    assert 'hizmeti hazır değil' not in invalid.get_data(as_text=True)
    assert 'href="/hazirlik/"' in invalid.get_data(as_text=True)


def test_article_plain_reader_and_same_book_navigation(site, backend):
    app, client, directory = site
    backend['routes']['/content/' + BOOK_NAME + '/A/Alt/Deneme'] = (200, 'text/html', (
        '<!doctype html><html><head><title>SECRET_HEAD</title></head><body>'
        '<h1>Türkçe &lt;script&gt;başlık&lt;/script&gt;</h1><p>Gerçek sentetik metin.</p>'
        '<script>SECRET_SCRIPT</script><style>SECRET_STYLE</style><svg>SECRET_SVG</svg>'
        '<form>SECRET_FORM</form><iframe>SECRET_FRAME</iframe><noscript>SECRET_NOSCRIPT</noscript>'
        '<a href="../Di%C4%9Fer#b">Diğer sayfa</a>'
        '<a href="https://evil.test/">Harici bağlantı</a><a href="javascript:alert(1)">Kod</a>'
        '<p>&lt;img src=x onerror=alert(1)&gt;</p></body></html>').encode())
    response = client.get('/hazirlik/oku/wikibooks-tr', query_string={'entry': 'A/Alt/Deneme'})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'Gerçek sentetik metin.' in html
    assert '&lt;img src=x onerror=alert(1)&gt;' in html
    assert 'entry=A%2FDi%C4%9Fer' in html
    assert '<img src=x' not in html
    for secret in ('SECRET_HEAD', 'SECRET_SCRIPT', 'SECRET_STYLE', 'SECRET_SVG', 'SECRET_FORM',
                   'SECRET_FRAME', 'SECRET_NOSCRIPT', 'https://evil.test/', 'javascript:'):
        assert secret not in html
    assert response.headers['Content-Security-Policy'].startswith("default-src 'self'")
    assert "script-src 'self'" in response.headers['Content-Security-Policy']
    backend['requests'].clear()
    assert client.get('/hazirlik/oku/unknown?entry=A/test').status_code == 404
    for entry in ('', '../secret', '/etc/passwd', '//evil.test', 'A/../../secret',
                  'A/%2e%2e/secret', 'A/%252e%252e/secret', 'file:///etc/passwd',
                  'A/\\secret', 'A/test?q=1', 'A/test#fragment', 'A/\x00', 'x' * 2049):
        response = client.get('/hazirlik/oku/wikibooks-tr', query_string={'entry': entry})
        assert response.status_code == 400, entry
    assert not backend['requests']


@pytest.mark.parametrize('body', [b'<broken', b'<html>not search</html>',
    b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss><channel>&x;</channel></rss>',
    '<!DOCTYPE rss [<!ENTITY x "bad">]><rss><channel>&x;</channel></rss>'.encode('utf-16'),
    b'x' * (256 * 1024 + 1)])
def test_invalid_search_xml_fails_cleanly(site, backend, body):
    app, client, directory = site
    backend['routes']['/search'] = (200, 'application/xml', body)
    response = client.get('/hazirlik/ara?kitap=wikibooks-tr&q=test')
    assert response.status_code == 503
    assert 'Kütüphane şu anda kullanılamıyor' in response.get_data(as_text=True)


@pytest.mark.parametrize('body', [
    b'<feed>' + b'<nested>' * 40 + b'</nested>' * 40 + b'</feed>',
    b'<feed>' + b'<entry/>' * 4097 + b'</feed>',
])
def test_catalog_rejects_xml_structure_resource_abuse(site, backend, body):
    app, client, directory = site
    backend['routes']['/catalog/v2/entries'] = (200, 'application/xml', body)
    response = client.get('/api/prepper/library')
    assert response.status_code == 503
    assert response.get_json() == {'error': 'Kütüphane şu anda kullanılamıyor.'}


def test_malformed_chunked_http_is_safe_unavailable(site, backend):
    app, client, directory = site
    backend['headers'] = {'/catalog/v2/entries': {'Transfer-Encoding': 'chunked'}}
    backend['routes']['/catalog/v2/entries'] = (200, 'application/xml', b'broken-chunk\r\n')
    assert client.get('/api/prepper/library').status_code == 503


def test_catalog_uses_content_link_not_metadata_name(site, backend):
    app, client, directory = site
    backend['routes']['/catalog/v2/entries'] = (200, 'application/atom+xml', (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><name>wikibooks_tr_all</name>'
        '<link type="text/html" href="/content/' + BOOK_NAME + '"/>'
        '<author><name>Not an archive</name></author></entry></feed>').encode())
    assert client.get('/api/prepper/library').get_json()['books'][0]['ready'] is True
    backend['routes']['/catalog/v2/entries'] = (200, 'application/atom+xml', (
        '<feed><entry><name>' + BOOK_NAME + '</name>'
        '<link type="text/html" href="https://evil.test/content/' + BOOK_NAME + '"/>'
        '</entry></feed>').encode())
    assert client.get('/api/prepper/library').get_json()['books'][0]['ready'] is False


@pytest.mark.parametrize('status,content_type,body', [
    (302, 'application/xml', b'<feed/>'),
    (503, 'application/xml', b'private internal failure'),
    (200, 'text/html', b'<feed/>'),
    (200, 'application/xml', b'<rss/>'),
    (200, 'application/xml', b'<!DOCTYPE feed><feed/>'),
    (200, 'application/xml', b'<!ENTITY x "secret"><feed/>'),
    (200, 'application/xml', b'<feed>\x00</feed>'),
    (200, 'application/xml', b'x' * (256 * 1024 + 1)),
])
def test_catalog_backend_failures_are_private_503(site, backend, status, content_type, body):
    app, client, directory = site
    backend['routes']['/catalog/v2/entries'] = (status, content_type, body)
    for path in ('/hazirlik/', '/api/prepper/library'):
        response = client.get(path)
        assert response.status_code == 503
        html = response.get_data(as_text=True)
        message = response.get_json()['error'] if response.is_json else html
        assert 'Kütüphane şu anda kullanılamıyor.' in message
        assert 'private internal failure' not in html
        assert '127.0.0.1' not in html
        assert str(directory) not in html
    assert '/secret-target' not in backend['requests']


@pytest.mark.parametrize('path', ['/hazirlik/', '/api/prepper/library',
    '/hazirlik/ara?kitap=wikibooks-tr&q=test', '/hazirlik/oku/wikibooks-tr?entry=Deneme'])
def test_socket_timeout_is_private_503(site, backend, monkeypatch, path):
    app, client, directory = site
    import prepper

    class TimeoutOpener:
        def open(self, url, timeout):
            assert timeout == 5
            raise TimeoutError('private network failure')

    monkeypatch.setattr(prepper, 'build_opener', lambda *args: TimeoutOpener())
    response = client.get(path)
    assert response.status_code == 503
    message = response.get_json()['error'] if response.is_json else response.get_data(as_text=True)
    assert 'Kütüphane şu anda kullanılamıyor.' in message
    assert 'private network failure' not in response.get_data(as_text=True)


def test_backend_refused_connection_is_safe(site, backend):
    app, client, directory = site
    import socket
    with socket.socket() as guard:
        guard.bind(('127.0.0.1', 0))
        app.config['PREPPER_KIWIX_BASE'] = 'http://127.0.0.1:' + str(guard.getsockname()[1])
        assert client.get('/api/prepper/library').status_code == 503


@pytest.mark.parametrize('base', ['https://127.0.0.1:8788', 'http://localhost:8788',
    'http://169.254.169.254:80', 'http://user@127.0.0.1:8788',
    'http://127.0.0.1:8788/secret', 'http://127.0.0.1:8788?x=1',
    'http://127.0.0.1:8788#secret', 'http://127.0.0.1:invalid'])
def test_backend_rejects_nonfixed_origins(site, backend, base):
    app, client, directory = site
    backend['requests'].clear()
    app.config['PREPPER_KIWIX_BASE'] = base
    assert client.get('/api/prepper/library').status_code == 503
    assert not backend['requests']


def test_backend_disables_environment_proxy(site, backend, monkeypatch):
    app, client, directory = site
    monkeypatch.setenv('HTTP_PROXY', 'http://127.0.0.1:1')
    monkeypatch.setenv('http_proxy', 'http://127.0.0.1:1')
    monkeypatch.setenv('NO_PROXY', '')
    monkeypatch.setenv('no_proxy', '')
    assert client.get('/api/prepper/library').status_code == 200


def test_backend_concurrency_limit_fails_closed_and_recovers(site, backend):
    app, client, directory = site
    from prepper import BACKEND_SLOTS
    assert BACKEND_SLOTS.acquire(blocking=False)
    assert BACKEND_SLOTS.acquire(blocking=False)
    try:
        assert client.get('/api/prepper/library').status_code == 503
        assert not backend['requests']
    finally:
        BACKEND_SLOTS.release()
        BACKEND_SLOTS.release()
    assert client.get('/api/prepper/library').status_code == 200


@pytest.mark.parametrize('change', [
    {'books': []}, {'upstream_commit': 'invalid'}, {'upstream_repo': 'other/repo'},
    {'book': {'id': '../secret'}}, {'book': {'filename': '../file.zim'}},
    {'book': {'source_url': 'https://evil.test/secret.zim'}}, {'book': {'size_bytes': True}},
    {'book': {'sha256': 'invalid'}}, {'book': {'language': 'en'}},
    {'book': {'name': '<script>\x00</script>'}}, {'book': {'license': ''}},
])
def test_invalid_manifest_is_safe_503(site, backend, change):
    app, client, directory = site
    data = manifest()
    if 'book' in change:
        data['books'][0].update(change['book'])
    else:
        data.update(change)
    (directory / 'library.json').write_text(json.dumps(data))
    assert client.get('/api/prepper/library').status_code == 503
    assert client.get('/hazirlik/ara?kitap=wikibooks-tr&q=test').status_code == 503


def test_catalog_never_echoes_unrecognized_manifest_fields(site, backend):
    app, client, directory = site
    data = manifest()
    data['local_path'] = '/private/operator-path'
    data['books'][0]['operator_notes'] = 'PRIVATE_OPERATOR_NOTE'
    (directory / 'library.json').write_text(json.dumps(data))
    response = client.get('/api/prepper/library')
    assert response.status_code == 200
    assert '/private/operator-path' not in response.get_data(as_text=True)
    assert 'PRIVATE_OPERATOR_NOTE' not in response.get_data(as_text=True)


def test_reader_and_links_are_bounded(site, backend):
    app, client, directory = site
    path = '/content/' + BOOK_NAME + '/Deneme'
    content = 'a' * 100001 + ''.join('<a href="Next' + str(i) + '">Next</a>' for i in range(110))
    backend['routes'][path] = (200, 'text/html', content.encode())
    from prepper import read_article, read_manifest
    book = read_manifest(directory / 'library.json')['books'][0]
    article = read_article(app, book, 'Deneme')
    assert len(article['text']) == 100000
    assert article['truncated'] is True
    assert len(article['links']) == 100
    backend['routes'][path] = (200, 'text/html', b'x' * (2 * 1024 * 1024 + 1))
    assert client.get('/hazirlik/oku/wikibooks-tr?entry=Deneme').status_code == 503
    backend['routes'][path] = (302, 'text/html', b'')
    assert client.get('/hazirlik/oku/wikibooks-tr?entry=Deneme').status_code == 503
    assert '/secret-target' not in backend['requests']
