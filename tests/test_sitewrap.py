"""Isolated route tests: no native mobile toolchains or URL requests."""
import io
import json
import struct
import zipfile
from functools import wraps

import pytest
from flask import Flask, jsonify, request
from jinja2 import DictLoader


@pytest.fixture
def app(tmp_path):
    from sitewrap import register_sitewrap
    app = Flask(__name__)
    app.config.update(TESTING=True, DATA_DIR=str(tmp_path), MAX_CONTENT_LENGTH=4096)
    app.jinja_loader = DictLoader({'sitewrap.html': '{{ authenticated }}'})
    def authorized():
        return request.headers.get('Authorization') == 'test-session'
    def protect(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not authorized():
                return jsonify(error='Önce giriş yapın.'), 401
            return fn(*args, **kwargs)
        return wrapped
    app.protect = protect
    @app.before_request
    def csrf():
        if request.method == 'POST' and (not request.is_json or request.headers.get('X-AgentHAL') != '1' or request.headers.get('Origin') != request.host_url.rstrip('/')):
            return jsonify(error='Güvenlik doğrulaması başarısız.'), 403
    register_sitewrap(app, authorized)
    return app


HEADERS = {'Authorization': 'test-session', 'X-AgentHAL': '1', 'Origin': 'http://localhost'}
BASE = dict(url='https://agenthal.tech/site', name='AgentHAL Türkçe', app_id='tech.agenthal.viewer', platform='webos', version='1.0.0', rights_confirmed=True)


def post(app, endpoint='export', **changes):
    return app.test_client().post('/api/sitewrap/' + endpoint, json={**BASE, **changes}, headers=HEADERS)


def archive(response):
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.mimetype == 'application/zip'
    return zipfile.ZipFile(io.BytesIO(response.data))


def test_webos_export_is_complete_hosted_project(app):
    z = archive(post(app))
    info = json.loads(z.read('appinfo.json'))
    assert info == dict(id=BASE['app_id'], title=BASE['name'], main='index.html', type='web', icon='icon.png', version='1.0.0', vendor='AgentHAL')
    assert 'location.replace' in z.read('index.html').decode()
    assert b'iframe' not in z.read('index.html')
    png = z.read('icon.png')
    assert png[:8] == b'\x89PNG\r\n\x1a\n'
    assert struct.unpack('>II', png[16:24]) == (80, 80)
    readme = z.read('README.md').decode()
    assert 'Developer Mode' in readme and 'internet' in readme
    assert 'ares-package' in readme and 'ares-install' in readme


@pytest.mark.parametrize('changes', [
    {'url': url} for url in [
        'http://example.com', 'https://localhost', 'https://127.0.0.1', 'https://[::1]',
        'https://[2001:4860:4860::8888]', 'https://2130706433', 'https://0177.0.0.1',
        'https://0x7f000001', 'https://192.168.1.2', 'https://10.0.0.1',
        'https://foo.local', 'https://foo.internal', 'https://example.com:444',
        'https://user:pass@example.com', 'https://example.com?token=x',
        'https://example.com#secret', 'https://example.com?', 'https://example.com#',
        'https://example.com\\\\@evil.com', 'https://example.com/\nfoo',
        'https://example.com/%0afoo', 'https://example.com.', 'https://foo',
    ]
] + [
    {'app_id': ident} for ident in ['com.x', 'Com.foo.app', 'com.class.app', 'android.foo.app', 'com.android.app', 'com.apple.foo', 'com.webos.foo', 'com.palm.foo', 'com.lge.foo', 'com.foo.x_y', 'com.foo.1x', 'com.foo.x;id', 'com.' + 'a'*120 + '.app']
] + [
    {'name': ''}, {'name': 'a'*61}, {'name': 'a\nb'}, {'name': 'bad\u202ename'},
    {'rights_confirmed': False}, {'rights_confirmed': 1}, {'platform': 'windows'},
] + [{'version': v} for v in ['1.2', '01.0.0', '1.0.0;ls', '1000.0.0', None]])
def test_invalid_inputs_are_turkish_errors(app, changes):
    response = post(app, **changes)
    assert response.status_code == 400
    assert isinstance(response.json['error'], str)


@pytest.mark.parametrize('body', [None, [], 'abc', 1, {}])
def test_invalid_json_shapes(app, body):
    response = app.test_client().post('/api/sitewrap/export', data=json.dumps(body), content_type='application/json', headers=HEADERS)
    assert response.status_code == 400


def test_android_export_is_native_safe_source(app):
    z = archive(post(app, platform='android', name='Türkçe " \' <&>'))
    assert {'settings.gradle', 'build.gradle', 'gradle.properties', 'app/build.gradle', 'app/src/main/AndroidManifest.xml'} <= set(z.namelist())
    manifest = z.read('app/src/main/AndroidManifest.xml').decode()
    import xml.etree.ElementTree as ET
    ET.fromstring(manifest)
    assert 'android.permission.INTERNET' in manifest
    assert 'usesCleartextTraffic="false"' in manifest
    code = z.read('app/src/main/java/tech/agenthal/viewer/MainActivity.java').decode()
    assert 'extends Activity' in code and 'new WebView' in code
    assert 'setAllowFileAccess(false)' in code and 'setAllowContentAccess(false)' in code
    assert 'addJavascriptInterface' not in code and 'Intent.parseUri' not in code
    assert 'getHost()' in code and 'getScheme()' in code and 'getPort()' in code
    assert 'ACTION_VIEW' in code and 'canGoBack()' in code
    assert 'onReceivedError' in code and 'onBackInvoked' in code
    assert "8.9.2" in z.read('build.gradle').decode()
    assert 'compileSdk 35' in z.read('app/build.gradle').decode()
    readme = z.read('README.md').decode()
    assert 'APK değildir' in readme and '8.11.1' in readme and 'JDK 17' in readme
    assert not any(n.endswith(('.apk', '.jar')) for n in z.namelist())


def test_android_main_frame_post_guard_and_redirect_limits_source_contract(app):
    """Generated-source contract only; not Android/WebView runtime validation."""
    z = archive(post(app, platform='android'))
    code = z.read('app/src/main/java/tech/agenthal/viewer/MainActivity.java').decode()
    import re
    intercept = re.search(r'WebResourceResponse shouldInterceptRequest\(WebView v, WebResourceRequest r\) \{(.*?)\n            \}', code, re.S)
    assert intercept, 'Ana çerçeve POST istekleri de denetlenmeli.'
    body = intercept.group(1)
    assert 'r.isForMainFrame() && !trusted(r.getUrl())' in body
    assert 'new WebResourceResponse(' in body
    assert 'new java.io.ByteArrayInputStream(' in body
    assert 'return null;' in body  # Trusted navigations and subresources use WebView.
    assert 'getMethod()' not in body  # Guard includes POST, not just GET/HEAD.
    assert 'startActivity' not in body and 'route(' not in body  # Background callback.
    started = re.search(r'void onPageStarted\(WebView v, String url, android.graphics.Bitmap icon\) \{(.*?)\n            \}', code, re.S)
    assert started and 'if (!trusted(Uri.parse(url)))' in started.group(1)
    assert 'v.stopLoading();' in started.group(1)
    readme = z.read('README.md').decode()
    assert 'harici POST istekleri tarayıcıya iletilmez' in readme
    assert 'yönlendirme zincirinin yalnız ilk adresi' in readme
    assert 'güvenlik sınırı değildir' in readme
    assert 'Yalnızca sahibi olduğunuz güvenilir siteler' in readme
    assert 'giriş ve ödeme' in readme
    assert 'Yalnızca aynı HTTPS sunucusu ve standart port WebView içinde açılır' not in readme


def test_ios_export_contains_xcodegen_project_and_safe_data(app):
    title = 'Türkçe " \\(evil) <&>'
    url = 'https://agenthal.tech/a%22b'
    z = archive(post(app, platform='ios', name=title, url=url))
    project = json.loads(z.read('project.yml'))  # JSON is a YAML subset.
    assert project['targets']['SiteWrapper']['platform'] == 'iOS'
    assert project['options']['minimumXcodeGenVersion'] == '2.42.0'
    assert {'path': 'Resources', 'buildPhase': 'resources'} in project['targets']['SiteWrapper']['sources']
    assert 'resources' not in project['targets']['SiteWrapper']
    import plistlib
    info = plistlib.loads(z.read('Info.plist'))
    assert info['CFBundleIdentifier'] == BASE['app_id']
    assert info['CFBundleDisplayName'] == title
    config = json.loads(z.read('Resources/Config.json'))
    assert config['url'] == url and config['title'] == title
    code = z.read('Sources/SiteWrapperApp.swift').decode()
    assert title not in code and url not in code
    assert 'WKNavigationDelegate' in code and 'decidePolicyFor' in code
    assert 'url.host' in code and 'url.scheme' in code and 'url.port' in code
    assert 'UIApplication.shared.open' in code
    assert 'didFailProvisionalNavigation' in code and 'goBack()' in code
    readme = z.read('README.md').decode()
    assert 'IPA değildir' in readme and 'macOS' in readme and '2.42.0' in readme
    assert 'imza' in readme and 'xcodegen generate' in readme
    assert not any(n.endswith('.ipa') for n in z.namelist())


def test_webos_unavailable_is_honest_503(app, monkeypatch):
    monkeypatch.delenv('WEBOS_PACKAGE_BIN', raising=False)
    app.config['WEBOS_PACKAGE_BIN'] = '/does/not/exist/ares-package'
    response = post(app, endpoint='webos')
    assert response.status_code == 503
    assert 'error' in response.json and 'webOS' in response.json['error']
    assert 'does/not/exist' not in response.json['error']
    assert post(app, endpoint='webos', platform='ios').status_code == 400
    assert post(app, endpoint='webos', rights_confirmed=False).status_code == 400
    assert app.test_client().post('/api/sitewrap/webos', json=BASE).status_code == 403
    assert app.test_client().post('/api/sitewrap/webos', json=BASE, headers={k:v for k,v in HEADERS.items() if k != 'Authorization'}).status_code == 401


def _resolve_package_cli(fallback=None):
    import os
    import shutil
    from pathlib import Path
    if fallback is None:
        fallback = Path('/opt/data/agenthal-tools/node_modules/.bin/ares-package')
    configured = os.environ.get('WEBOS_PACKAGE_BIN')
    candidate = configured or shutil.which('ares-package') or str(fallback)
    executable = shutil.which(candidate)
    if configured:
        assert executable, 'WEBOS_PACKAGE_BIN çalıştırılabilir bir CLI olmalıdır.'
    return executable


@pytest.fixture
def package_cli():
    import subprocess
    executable = _resolve_package_cli()
    if executable is None:
        pytest.skip('Resmî webOS CLI bu ortamda kurulu değil.')
    result = subprocess.run([executable, '--version'], capture_output=True, timeout=15, check=True)
    assert b'Version' in result.stdout
    return executable


@pytest.mark.parametrize('source', ['env', 'path', 'fallback'])
def test_cli_resolver_precedence(tmp_path, monkeypatch, source):
    configured = tmp_path / 'configured' / 'ares-package'
    discovered = tmp_path / 'path' / 'ares-package'
    fallback = tmp_path / 'dev' / 'ares-package'
    for executable in (configured, discovered, fallback):
        executable.parent.mkdir()
        executable.write_text('#!/bin/sh\nexit 0\n')
        executable.chmod(0o755)
    monkeypatch.delenv('WEBOS_PACKAGE_BIN', raising=False)
    monkeypatch.setenv('PATH', str(discovered.parent) if source != 'fallback' else '')
    if source == 'env':
        monkeypatch.setenv('WEBOS_PACKAGE_BIN', str(configured))
    expected = {'env': configured, 'path': discovered, 'fallback': fallback}[source]
    assert _resolve_package_cli(fallback) == str(expected)


def _ar_members(content):
    assert content.startswith(b'!<arch>\n')
    offset, members = 8, {}
    while offset < len(content):
        header = content[offset:offset + 60]
        assert header[58:60] == b'`\n'
        size = int(header[48:58])
        name = header[:16].decode().strip().rstrip('/')
        offset += 60
        members[name] = content[offset:offset + size]
        offset += size + size % 2
    return members


@pytest.mark.parametrize('source', ['config', 'env', 'path'])
def test_real_official_cli_returns_real_ipk_and_cleans_temp(app, monkeypatch, source, package_cli):
    import os
    from pathlib import Path
    cli = Path(package_cli)
    monkeypatch.delenv('WEBOS_PACKAGE_BIN', raising=False)
    if source == 'config':
        app.config['WEBOS_PACKAGE_BIN'] = str(cli)
    elif source == 'env':
        monkeypatch.setenv('WEBOS_PACKAGE_BIN', str(cli))
    else:
        monkeypatch.setenv('PATH', str(cli.parent) + os.pathsep + os.environ['PATH'])
    response = post(app, endpoint='webos')
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.mimetype == 'application/octet-stream'
    assert '.ipk' in response.headers['Content-Disposition']
    members = _ar_members(response.data)
    assert members['debian-binary'] == b'2.0\n'
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(members['data.tar.gz'])) as tar:
        names = tar.getnames()
        appinfo = next(n for n in names if n.endswith('/appinfo.json'))
        assert json.load(tar.extractfile(appinfo))['id'] == BASE['app_id']
        html = next(n for n in names if n.endswith('/index.html'))
        assert b'location.replace' in tar.extractfile(html).read()
    assert list(Path(app.config['DATA_DIR']).iterdir()) == []


@pytest.mark.parametrize('endpoint', ['export', 'webos'])
def test_process_wide_capacity_returns_turkish_429(app, endpoint):
    import sitewrap
    gate = getattr(sitewrap, '_CAPACITY', None)
    assert gate is not None, 'Üretim kapasitesi tüm uygulamalar arasında sınırlandırılmalı.'
    held = 0
    try:
        while gate.acquire(blocking=False):
            held += 1
        response = post(app, endpoint=endpoint)
        assert response.status_code == 429
        assert 'error' in response.json
        assert int(response.headers['Retry-After']) > 0
    finally:
        for _ in range(held):
            gate.release()
    assert post(app).status_code == 200


@pytest.mark.parametrize('url', [
    'https://agenthal.tech/"bad', 'https://agenthal.tech/<tag>', 'https://agenthal.tech/a%',
    'https://agenthal.tech/a%zz', 'https://agenthal.tech/[bad]', 'https://agenthal.tech/`bad',
])
def test_url_path_must_obey_rfc3986_syntax(app, url):
    assert post(app, url=url).status_code == 400


@pytest.mark.parametrize('name', ['@string/not_a_resource', '?attr/not_a_resource', '100% Türkçe'])
def test_android_label_is_literal_android_resource(app, name):
    z = archive(post(app, platform='android', name=name))
    import xml.etree.ElementTree as ET
    label = ET.fromstring(z.read('app/src/main/res/values/strings.xml')).find('string')
    assert label.get('formatted') == 'false'
    assert label.text.startswith('"') and label.text.endswith('"')


@pytest.mark.parametrize('endpoint', ['export', 'webos'])
def test_oversized_request_returns_turkish_json(app, endpoint):
    response = post(app, endpoint=endpoint, name='a'*5000)
    assert response.status_code == 413
    assert response.is_json and 'error' in response.json
    assert 'büyük' in response.json['error']


@pytest.mark.parametrize('failure', ['timeout', 'exit', 'missing', 'invalid', 'symlink', 'oversize'])
@pytest.mark.parametrize('layout', ['local', 'production'])
def test_packaging_failures_cleanup_and_do_not_expose_process_details(app, monkeypatch, tmp_path, failure, layout):
    import sitewrap
    from pathlib import Path
    cli = tmp_path / layout / 'node_modules' / '.bin' / 'ares-package'
    cli.parent.mkdir(parents=True)
    cli.write_text('#!/bin/sh\nexit 0\n')
    cli.chmod(0o755)
    monkeypatch.setenv('WEBOS_PACKAGE_BIN', str(cli))
    calls = []
    def run(command, **options):
        calls.append(command)
        assert command[0] == str(cli)
        assert isinstance(command, list) and command[0].endswith('/ares-package')
        assert options.get('shell', False) is False
        assert 0 < options['timeout'] <= 60
        root = Path(options['cwd'])
        assert Path(options['env']['HOME']) == root
        assert Path(options['env']['TMPDIR']) == root
        assert root.parent == Path(app.config['DATA_DIR'])
        if failure == 'timeout':
            raise sitewrap.subprocess.TimeoutExpired(command, options['timeout'], output=b'SECRET_LOG')
        if failure == 'exit':
            raise sitewrap.subprocess.CalledProcessError(1, command, output=b'SECRET_LOG')
        output = Path(command[-1]) / 'fake.ipk'
        if failure == 'invalid':
            output.write_bytes(b'not a real ipk')
        elif failure == 'symlink':
            output.symlink_to(root / 'source' / 'icon.png')
        elif failure == 'oversize':
            with output.open('wb') as stream:
                stream.truncate(9 * 1024 * 1024)
    monkeypatch.setattr(sitewrap.subprocess, 'run', run)
    response = post(app, endpoint='webos')
    assert len(calls) == 1
    assert response.status_code == 503
    assert 'SECRET_LOG' not in response.get_data(as_text=True)
    assert response.is_json and 'error' in response.json
    assert list(Path(app.config['DATA_DIR']).glob('sitewrap-*')) == []
    assert post(app).status_code == 200  # Capacity is released even on failure.


def test_packager_receives_only_minimal_system_environment(app, monkeypatch, tmp_path):
    import os
    from pathlib import Path
    import sitewrap
    cli = tmp_path / 'ares-package'
    cli.write_text('#!/bin/sh\nexit 0\n')
    cli.chmod(0o755)
    app.config['WEBOS_PACKAGE_BIN'] = str(cli)
    forbidden = ['SITE_TOKEN', 'DATABASE_URL', 'AWS_SECRET_ACCESS_KEY', 'HTTPS_PROXY',
                 'http_proxy', 'ALL_PROXY', 'NO_PROXY', 'NODE_OPTIONS', 'UNEXPECTED_SETTING']
    for name in forbidden:
        monkeypatch.setenv(name, 'must-not-reach-cli')
    monkeypatch.setenv('LANG', 'C.UTF-8')
    monkeypatch.setenv('LC_ALL', 'C.UTF-8')
    calls = []
    def run(command, **options):
        calls.append(options)
    monkeypatch.setattr(sitewrap.subprocess, 'run', run)
    assert post(app, endpoint='webos').status_code == 503  # No output from this spy.
    assert len(calls) == 1
    options = calls[0]
    env = options['env']
    assert not set(forbidden) & env.keys()
    assert env['PATH'] == os.environ['PATH']
    assert env['LANG'] == env['LC_ALL'] == 'C.UTF-8'
    assert set(env) <= {'PATH', 'LANG', 'LANGUAGE', 'LC_ALL', 'LC_CTYPE', 'TZ', 'SystemRoot', 'WINDIR', 'HOME', 'TMPDIR'}
    assert Path(env['HOME']) == Path(env['TMPDIR']) == Path(options['cwd'])
    assert not Path(options['cwd']).exists()


@pytest.mark.parametrize('platform', ['webos', 'android', 'ios'])
def test_exports_never_resolve_or_fetch_user_hosts(app, monkeypatch, platform):
    import socket
    def blocked(*args, **kwargs):
        raise AssertionError('Dış ağa erişim olmamalı.')
    monkeypatch.setattr(socket, 'getaddrinfo', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)
    z = archive(post(app, platform=platform, url='https://does-not-exist.example/path%20value'))
    assert all(not name.startswith('/') and '..' not in name.split('/') for name in z.namelist())
    assert sum(item.file_size for item in z.infolist()) < 100_000


def test_agenthal_namespace_is_not_an_os_reserved_prefix(app):
    assert post(app, app_id='com.agenthal.deneme').status_code == 200


def test_page_and_post_auth_csrf(app):
    client = app.test_client()
    assert client.get('/uygulama-cevirici/').data == b'False'
    assert client.get('/uygulama-cevirici/', headers=HEADERS).data == b'True'
    assert client.post('/api/sitewrap/export', json=BASE).status_code == 403
    assert client.post('/api/sitewrap/export', json=BASE, headers={k:v for k,v in HEADERS.items() if k != 'Authorization'}).status_code == 401
