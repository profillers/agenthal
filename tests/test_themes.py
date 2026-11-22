"""Theme contract: real rendered templates, external assets, strict enum."""
from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess

import pytest
from jinja2 import Environment, FileSystemLoader
from test_auth import factory, TOKEN

ROOT = Path(__file__).resolve().parents[1]
THEMES = [('android', 'Android'), ('ios', 'iOS'), ('dashboard', 'Dashboard'),
          ('editorial', 'Editoryal'), ('gece', 'Gece')]


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


@pytest.mark.parametrize('authenticated', [False, True])
def test_every_page_has_shared_accessible_selector(tmp_path, monkeypatch, authenticated):
    app = factory(tmp_path, monkeypatch)
    app.config['PREPPER_MANIFEST'] = str(tmp_path / 'missing-library.json')
    try:
        client = app.test_client()
        if authenticated:
            client.post('/login', json={'key': TOKEN}, headers={
                'X-AgentHAL': '1', 'Origin': 'http://localhost'})
        for route in ['/', '/cepte/', '/uygulama-cevirici/', '/dosya-donustur/', '/hazirlik/']:
            response = client.get(route)
            # The missing test manifest keeps HAS unavailable, not retired.
            expected = 503 if authenticated and route == '/hazirlik/' else 200
            assert response.status_code == expected
            html = response.get_data(as_text=True)
            elements = Markup(html).elements
            selects = [attrs for tag, attrs in elements if tag == 'select' and 'data-theme-select' in attrs]
            assert len(selects) == 1, route
            assert any(tag == 'label' and attrs.get('for') == selects[0]['id'] for tag, attrs in elements)
            # Other live tools have format/book selectors; inspect only the theme control.
            import re
            theme_select = re.search(r'<select\b[^>]*\bdata-theme-select\b[^>]*>(.*?)</select>', html, re.S)
            assert theme_select is not None
            theme_options = Markup(theme_select.group(1)).elements
            assert [attrs['value'] for tag, attrs in theme_options if tag == 'option'] == [key for key, _ in THEMES]
            for key, label in THEMES:
                assert f'value="{key}"' in html and f'>{label}</option>' in html
            assert 'value="gece" selected' in html
            assert TOKEN not in html
    finally:
        app.extensions['jobs'].close()


def test_all_templates_apply_external_theme_script_before_styles():
    env = Environment(loader=FileSystemLoader(ROOT / 'templates'), autoescape=True)
    for name in ['portal.html', 'cepte.html', 'onepiece.html', 'mobility.html', 'index.html']:
        # Public branch needs no feed data.
        html = env.get_template(name).render(authenticated=False, apps=[])
        elements = Markup(html).elements
        script = next(attrs for tag, attrs in elements if tag == 'script' and attrs.get('src') == '/static/themes.js')
        assert 'defer' not in script and 'async' not in script
        assert html.index('/static/themes.js') < html.index('rel="stylesheet"')
        assert html.index('/static/themes.css') > html.rindex('/static/' + ('app.css' if name in ['cepte.html', 'index.html'] else {'portal.html':'portal.css', 'onepiece.html':'onepiece.css', 'mobility.html':'mobility.css'}[name]))
        assert '<html lang="tr" data-theme="gece">' in html
        assert '<meta name="color-scheme" content="dark light">' in html
        assert 'data-theme-select' in html
        assert not any(tag == 'script' and 'src' not in attrs for tag, attrs in elements)


def test_theme_runtime_validation_and_storage():
    assert (ROOT / 'static/themes.js').exists(), 'shared theme runtime missing'
    node = shutil.which('node')
    if not node:
        pytest.skip('Node unavailable; browser verification needed')
    result = subprocess.run([node, str(ROOT / 'tests/theme_runtime.cjs'),
                             str(ROOT / 'static/themes.js')], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_theme_styles_cover_palette_accessibility_and_composition():
    import re
    css_file = ROOT / 'static/themes.css'
    assert css_file.exists(), 'shared theme stylesheet missing'
    css = css_file.read_text()
    assert '@import' not in css and 'url(' not in css
    for theme in ['android', 'ios', 'dashboard', 'editorial', 'gece']:
        assert f':root[data-theme="{theme}"]' in css
    for selector in ['.theme-control', '[data-theme-select]', ':focus-visible',
                     '.app-art', '.app-art>span', '.nav-item.active',
                     '.format:has(input:checked)', 'input[type=url]',
                     '.workspace button:hover', '.state-unavailable', '.is-stale']:
        assert selector in css, selector
    assert 'min-height: 44px' in css
    for theme in ['android', 'ios', 'dashboard', 'editorial']:
        block = re.search(r':root\[data-theme="' + theme + r'"\]\s*\{([^}]+)', css).group(1)
        tokens = dict(re.findall(r'--([\w-]+):\s*(#[0-9a-fA-F]{6})', block))
        for name in ['bg', 'surface', 'sidebar', 'ink', 'muted', 'subtle', 'accent', 'accent-ink', 'danger', 'warning']:
            assert name in tokens, (theme, name)
        def lum(hexcolor):
            rgb = [int(hexcolor[i:i+2], 16) / 255 for i in (1, 3, 5)]
            return sum((v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4) * weight
                       for v, weight in zip(rgb, [.2126, .7152, .0722]))
        def contrast(a, b):
            x, y = sorted([lum(tokens[a]), lum(tokens[b])])
            return (y + .05) / (x + .05)
        for foreground, background in [('ink','bg'), ('muted','surface'), ('subtle','bg'),
                                       ('accent','surface'), ('accent-ink','accent'),
                                       ('danger','surface'), ('warning','surface')]:
            assert contrast(foreground, background) >= 4.5, (theme, foreground, background)
    # Composition is deliberately theme-scoped, not only token replacement.
    for theme in ['android', 'ios', 'dashboard', 'editorial']:
        assert re.search(r'\[data-theme="' + theme + r'"\] \.app-card\s*\{', css)
        assert re.search(r'\[data-theme="' + theme + r'"\] \.hub-layout\s*\{', css)
