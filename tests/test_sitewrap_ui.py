"""Source-export wizard contract, tested before implementation."""
import json
import shutil
import subprocess

import pytest
from pathlib import Path
from html.parser import HTMLParser
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]

class Elements(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.items = []
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        self.items.append((tag, dict(attrs)))

def render(authenticated):
    env = Environment(loader=FileSystemLoader(ROOT / 'templates'), autoescape=True)
    return env.get_template('sitewrap.html').render(authenticated=authenticated)

def test_wizard_has_real_output_labels_and_accessible_fields():
    html = render(True)
    items = Elements(html).items
    ids = {a.get('id') for _, a in items}
    assert {'wrap-form','wrap-url','wrap-name','wrap-id','wrap-version','wrap-rights','wrap-status','wrap-download'} <= ids
    for ident in ['wrap-url','wrap-name','wrap-id','wrap-version','wrap-rights']:
        assert any(t == 'label' and a.get('for') == ident for t,a in items)
    assert [a['value'] for t,a in items if t=='input' and a.get('name')=='platform'] == ['webos','android','ios']
    assert 'IPK' in html and 'Kaynak ZIP' in html and 'IPA' in html and 'APK' in html
    assert 'Samsung' in html and 'kumanda' in html and 'garanti' in html
    assert any(t=='a' and a.get('href')=='/' for t,a in items)
    assert any(t=='select' and 'data-theme-select' in a for t,a in items)
    assert not any(t=='script' and 'src' not in a for t,a in items)
    assert not any(any(k.startswith('on') for k in a) for _,a in items)

@pytest.mark.parametrize('platform,icon', [('webos', 'Tek renk'), ('android', 'Geometrik'), ('ios', 'Eklenmeli')])
def test_icon_description_matches_platform_without_ios_builtin_promise(platform, icon):
    html = render(True)
    assert any(a.get('id') == 'output-icon' for _, a in Elements(html).items)
    assert '<dd>AgentHAL</dd>' not in html
    node = shutil.which('node')
    assert node, 'Arayüz davranış testi için Node.js gereklidir.'
    harness = r'''
const fs = require('fs');
const vm = require('vm');
const elements = new Map();
let selected = 'webos';
const callbacks = {};
function element(selector) {
  if (!elements.has(selector)) elements.set(selector, {
    textContent: '', dataset: {}, addEventListener: () => {}, removeAttribute: () => {}
  });
  return elements.get(selector);
}
const form = element('#wrap-form');
form.querySelector = () => ({value: selected});
form.addEventListener = (event, fn) => { callbacks[event] = fn; };
const context = {
  document: {querySelector: element},
  window: {addEventListener: () => {}},
  URL: {revokeObjectURL: () => {}}
};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
selected = process.argv[2];
callbacks.input();
console.log(JSON.stringify(element('#output-icon').textContent));
'''
    result = subprocess.run([node, '-e', harness, str(ROOT / 'static/sitewrap.js'), platform],
                            capture_output=True, text=True, check=True, timeout=15)
    assert json.loads(result.stdout) == icon


def test_public_page_shows_login_not_export_form():
    html = render(False)
    assert 'id="login-form"' in html
    assert 'id="wrap-form"' not in html
    assert 'data-next="/uygulama-cevirici/"' in html
    assert '/static/app.js' in html

def test_assets_exist_and_use_protected_real_endpoints():
    script = (ROOT/'static/sitewrap.js').read_text()
    css = (ROOT/'static/sitewrap.css').read_text()
    assert '/api/sitewrap/export' in script and '/api/sitewrap/webos' in script
    assert "'X-AgentHAL': '1'" in script
    assert 'createObjectURL' in script and 'revokeObjectURL' in script
    assert 'textContent' in script and 'innerHTML' not in script
    assert 'prefers-reduced-motion' in css and '@media' in css
