"""Read the small administrator-owned application registry."""
import json
from pathlib import Path
import re


def load_catalog(path):
    content = Path(path).read_text(encoding='utf-8')
    if len(content) > 65536:
        raise ValueError('Catalog too large')
    entries = json.loads(content)
    if not isinstance(entries, list) or len(entries) > 100:
        raise ValueError('Catalog must be a bounded list')
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('Invalid catalog entry')
        ident = entry.get('id', '')
        route = entry.get('path', '')
        if not isinstance(ident, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,63}', ident) or ident in seen:
            raise ValueError('Invalid or duplicate app id')
        if not isinstance(route, str) or not re.fullmatch(r'/(?:[a-z0-9][a-z0-9-]*/)+', route):
            raise ValueError('Application link must be a local directory path')
        for field in ('name', 'description', 'category', 'icon'):
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 500:
                raise ValueError('Invalid app text')
        formats = entry.get('formats')
        if not isinstance(formats, list) or len(formats) > 10 or any(not isinstance(v, str) or len(v) > 32 for v in formats):
            raise ValueError('Invalid formats')
        seen.add(ident)
    return entries
