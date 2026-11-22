"""HAS arşivleri için salt okunur, sabit Kiwix arka uçlu kütüphane."""
import json
import os
import re
import threading
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit, urljoin, unquote, quote, urlencode
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
import xml.etree.ElementTree as ET

from flask import jsonify, render_template, request

BACKEND_SLOTS = threading.BoundedSemaphore(2)
XML_LIMIT = 256 * 1024


class LibraryUnavailable(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_manifest(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise LibraryUnavailable()
    data = json.loads(raw)
    if (not isinstance(data, dict) or data.get('upstream_repo') != 'schematrix/HAS_Prepper_Disk'
            or not isinstance(data.get('upstream_commit'), str)
            or not re.fullmatch(r'[a-f0-9]{40}', data['upstream_commit'])
            or not isinstance(data.get('books'), list) or not 1 <= len(data['books']) <= 20):
        raise LibraryUnavailable()
    ids, names = set(), set()
    for book in data['books']:
        if not isinstance(book, dict):
            raise LibraryUnavailable()
        for field in ('id', 'name', 'language', 'book_name', 'filename', 'sha256', 'source_url', 'license'):
            value = book.get(field)
            if (not isinstance(value, str) or not value or len(value) > 1024
                    or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
                raise LibraryUnavailable()
        if (not re.fullmatch(r'[a-z][a-z0-9-]{0,63}', book['id'])
                or not re.fullmatch(r'[A-Za-z0-9_\-]+_\d{4}-\d{2}', book['book_name'])
                or book['filename'] != book['book_name'] + '.zim'
                or book['language'] != 'tr'
                or not re.fullmatch(r'[a-f0-9]{64}', book['sha256'])
                or type(book.get('size_bytes')) is not int or not 0 < book['size_bytes'] <= 1024**4
                or book['id'] in ids or book['book_name'] in names):
            raise LibraryUnavailable()
        source = urlsplit(book['source_url'])
        if (source.scheme != 'https' or source.netloc != 'download.kiwix.org'
                or source.query or source.fragment
                or not re.fullmatch(r'/zim/[a-z0-9_-]+/' + re.escape(book['filename']), source.path)):
            raise LibraryUnavailable()
        ids.add(book['id'])
        names.add(book['book_name'])
    # Never echo operator-only metadata or local paths from this private file.
    public_fields = ('id', 'name', 'language', 'book_name', 'filename', 'sha256',
                     'source_url', 'license', 'size_bytes')
    return {'upstream_repo': data['upstream_repo'], 'upstream_commit': data['upstream_commit'],
            'books': [{key: book[key] for key in public_fields} for book in data['books']]}


def backend_get(app, path, limit, content_types):
    base = app.config.get('PREPPER_KIWIX_BASE', os.environ.get('PREPPER_KIWIX_BASE', 'http://127.0.0.1:8788'))
    parsed = urlsplit(base)
    if (parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or parsed.username
            or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment
            or parsed.netloc != '127.0.0.1:' + str(parsed.port)):
        raise LibraryUnavailable()
    if not BACKEND_SLOTS.acquire(timeout=0.1):
        raise LibraryUnavailable()
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(base.rstrip('/') + path, timeout=5) as response:
            if response.headers.get_content_type() not in content_types:
                raise LibraryUnavailable()
            body = response.read(limit + 1)
            if len(body) > limit:
                raise LibraryUnavailable()
            return body
    except HTTPException as exc:
        raise LibraryUnavailable() from exc
    finally:
        BACKEND_SLOTS.release()


def parse_xml(raw):
    if len(raw) > XML_LIMIT:
        raise LibraryUnavailable()
    text = raw.decode('utf-8-sig', errors='strict')
    if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper() or '\x00' in text:
        raise LibraryUnavailable()
    root = ET.fromstring(text)
    stack, count = [(root, 1)], 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if depth > 32 or count > 4096:
            raise LibraryUnavailable()
        stack.extend((child, depth + 1) for child in node)
    return root


def local_name(node):
    return node.tag.rsplit('}', 1)[-1]


def library(app):
    data = read_manifest(app.config.get('PREPPER_MANIFEST', os.environ.get(
        'PREPPER_MANIFEST', '/opt/agenthal/content/prepper-library.json')))
    root = parse_xml(backend_get(app, '/catalog/v2/entries', XML_LIMIT,
                               {'application/atom+xml', 'application/xml', 'text/xml'}))
    if local_name(root) != 'feed':
        raise LibraryUnavailable()
    content_links = {node.get('href') for entry in root if local_name(entry) == 'entry'
                     for node in entry if local_name(node) == 'link'
                     and node.get('type') == 'text/html'}
    books = [dict(book, ready='/content/' + book['book_name'] in content_links,
                  archive_date=book['book_name'][-7:]) for book in data['books']]
    return dict(data, books=books)


def valid_entry(entry):
    if (not isinstance(entry, str) or not entry or len(entry) > 2048
            or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in entry)
            or any(c in entry for c in ('%', '\\', '?', '#', ':'))
            or any(part in ('', '.', '..') for part in entry.split('/'))):
        raise ValueError('Geçersiz arşiv yolu.')
    return entry


def internal_entry(book, href, current_path):
    if (not isinstance(href, str) or len(href) > 4096
            or any(ord(c) < 32 or ord(c) == 127 for c in href) or '\\' in href):
        return None
    try:
        # A synthetic origin resolves archive-relative paths; it is never fetched.
        origin = 'http://archive.invalid'
        resolved = urlsplit(urljoin(origin + current_path, href))
        prefix = '/content/' + book['book_name'] + '/'
        if resolved.scheme != 'http' or resolved.netloc != 'archive.invalid' or resolved.query:
            return None
        if not resolved.path.startswith(prefix):
            return None
        return valid_entry(unquote(resolved.path[len(prefix):], errors='strict'))
    except (ValueError, UnicodeError):
        return None


def reader_url(book, entry):
    return '/hazirlik/oku/' + book['id'] + '?' + urlencode({'entry': entry})


def search_archive(app, book, query):
    path = '/search?' + urlencode({'books.name': book['book_name'], 'pattern': query,
                                   'format': 'xml', 'pageLength': 20})
    root = parse_xml(backend_get(app, path, XML_LIMIT,
                                {'application/rss+xml', 'application/xml', 'text/xml'}))
    if local_name(root) != 'rss' or not any(local_name(n) == 'channel' for n in root):
        raise LibraryUnavailable()
    results = []
    for item in root.iter():
        if local_name(item) != 'item':
            continue
        fields = {local_name(child): ''.join(child.itertext()) for child in item}
        entry = internal_entry(book, fields.get('link', ''),
                               '/content/' + book['book_name'] + '/')
        if entry:
            snippet = PlainReader(book, '/content/' + book['book_name'] + '/')
            snippet.feed(fields.get('description', '')[:10000])
            snippet.close()
            results.append({'title': fields.get('title', entry)[:1000],
                            'url': reader_url(book, entry),
                            'description': ''.join(snippet.parts).strip()[:2000]})
        if len(results) == 20:
            break
    return results


class PlainReader(HTMLParser):
    BLOCKED = {'head', 'script', 'style', 'svg', 'form', 'iframe', 'noscript', 'object',
               'embed', 'template', 'math'}
    BREAKS = {'p', 'div', 'br', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'tr',
              'section', 'article', 'blockquote', 'pre', 'hr'}

    def __init__(self, book, path):
        super().__init__(convert_charrefs=True)
        self.book, self.path = book, path
        self.blocked = []
        self.parts, self.links, self.seen = [], [], set()
        self.length = 0
        self.anchor = None
        self.truncated = False

    def append(self, text):
        remaining = 100000 - self.length
        self.parts.append(text[:remaining])
        self.length += min(len(text), remaining)
        if len(text) > remaining:
            self.truncated = True

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCKED:
            self.blocked.append(tag)
        if self.blocked:
            return
        if tag in self.BREAKS:
            self.append('\n')
        if tag == 'a':
            entry = internal_entry(self.book, dict(attrs).get('href', ''), self.path)
            self.anchor = {'entry': entry, 'label': ''} if entry else None

    def handle_startendtag(self, tag, attrs):
        if tag not in self.BLOCKED:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.blocked:
            if tag == self.blocked[-1]:
                self.blocked.pop()
            return
        if tag in self.BREAKS:
            self.append('\n')
        if tag == 'a' and self.anchor:
            entry = self.anchor['entry']
            if entry not in self.seen and len(self.links) < 100:
                self.links.append({'url': reader_url(self.book, entry),
                                   'title': self.anchor['label'].strip() or entry})
                self.seen.add(entry)
            self.anchor = None

    def handle_data(self, data):
        if not self.blocked:
            self.append(data)
            if self.anchor:
                self.anchor['label'] = (self.anchor['label'] + data)[:500]


def read_article(app, book, entry):
    path = '/content/' + book['book_name'] + '/' + quote(entry, safe='/')
    raw = backend_get(app, path, 2 * 1024 * 1024, {'text/html', 'application/xhtml+xml'})
    parser = PlainReader(book, path)
    parser.feed(raw.decode('utf-8', errors='replace'))
    parser.close()
    return {'text': ''.join(parser.parts).strip(), 'links': parser.links,
            'truncated': parser.truncated, 'title': entry.rsplit('/', 1)[-1].replace('_', ' ')}


def register_prepper(app, authorized):
    def unavailable():
        return render_template('prepper.html', authenticated=True,
                               error='Kütüphane şu anda kullanılamıyor.'), 503

    def get_library():
        try:
            return library(app)
        except (OSError, ValueError, TypeError, ET.ParseError):
            return None

    @app.get('/hazirlik/')
    def prepper_home():
        if not authorized():
            return render_template('prepper.html', authenticated=False)
        data = get_library()
        if data is None:
            return unavailable()
        return render_template('prepper.html', authenticated=True, library=data,
                               ready_count=sum(book['ready'] for book in data['books']))

    def selected_book(book_id):
        data = read_manifest(app.config.get('PREPPER_MANIFEST', os.environ.get(
            'PREPPER_MANIFEST', '/opt/agenthal/content/prepper-library.json')))
        return next((book for book in data['books'] if book['id'] == book_id), None)

    @app.get('/hazirlik/ara')
    @app.protect
    def prepper_search():
        query = request.args.get('q', '')
        if not query.strip() or len(query) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in query):
            return render_template('prepper.html', authenticated=True,
                                   error='Arama için 1–200 karakter girin.'), 400
        try:
            book = selected_book(request.args.get('kitap'))
            if book is None:
                return render_template('prepper.html', authenticated=True,
                                       error='Arşiv bulunamadı.'), 404
            results = search_archive(app, book, query)
        except (OSError, ValueError, TypeError, ET.ParseError):
            return unavailable()
        return render_template('prepper.html', authenticated=True, book=book,
                               query=query, results=results)

    @app.get('/hazirlik/oku/<book_id>')
    @app.protect
    def prepper_read(book_id):
        try:
            entry = valid_entry(request.args.get('entry', ''))
        except ValueError:
            return render_template('prepper.html', authenticated=True,
                                   error='Geçersiz arşiv yolu.'), 400
        try:
            book = selected_book(book_id)
            if book is None:
                return render_template('prepper.html', authenticated=True,
                                       error='Arşiv bulunamadı.'), 404
            article = read_article(app, book, entry)
        except (OSError, ValueError, TypeError):
            return unavailable()
        return render_template('prepper.html', authenticated=True, book=book, article=article)

    @app.get('/api/prepper/library')
    @app.protect
    def prepper_library():
        data = get_library()
        if data is None:
            return jsonify(error='Kütüphane şu anda kullanılamıyor.'), 503
        return jsonify(data)
