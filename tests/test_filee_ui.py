from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess

from test_filee import app, login

ROOT = Path(__file__).resolve().parents[1]


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_conversion_page_has_accessible_upload_and_strict_csp(app):
    client = login(app)
    response = client.get('/dosya-donustur/')
    assert response.status_code == 200
    tags = Markup(response.text).tags
    upload = next(attrs for tag, attrs in tags if tag == 'input' and attrs.get('type') == 'file')
    assert upload['accept'] == '.png,.jpg,.jpeg,.webp,.mp4'
    assert any(tag == 'label' and attrs.get('for') == upload['id'] for tag, attrs in tags)
    assert any(tag == 'form' and attrs.get('id') == 'filee-form' for tag, attrs in tags)
    assert any(tag == 'div' and attrs.get('id') == 'filee-drop' for tag, attrs in tags)
    assert any(attrs.get('role') == 'status' and attrs.get('aria-live') == 'polite' for _, attrs in tags)
    for tag, attrs in tags:
        assert 'style' not in attrs
        assert not any(key.startswith('on') for key in attrs)
        assert tag != 'script' or attrs.get('src', '').startswith('/static/')
    assert response.text.index('/static/themes.js') < response.text.index('rel="stylesheet"')
    assert response.text.index('/static/filee.css') < response.text.index('/static/themes.css')
    assert 'script-src \'self\'' in response.headers['Content-Security-Policy']
    assert len([1 for tag, attrs in tags if tag == 'option' and attrs.get('value') in ('gece','android','ios','dashboard','editorial')]) == 5
    assert '20 MiB' in response.text and '50 MiB' in response.text
    assert client.get('/static/filee.js').status_code == 200
    assert client.get('/static/filee.css').status_code == 200


def test_filee_javascript_runtime():
    result = subprocess.run([shutil.which('node'), str(ROOT / 'tests/filee_runtime.cjs'), str(ROOT / 'static/filee.js')], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
