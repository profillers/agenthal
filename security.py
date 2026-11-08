import ipaddress
from urllib.parse import urlsplit, parse_qs, unquote

HOSTS = frozenset('youtube.com www.youtube.com m.youtube.com youtu.be instagram.com www.instagram.com facebook.com www.facebook.com m.facebook.com fb.watch tiktok.com www.tiktok.com vm.tiktok.com vt.tiktok.com vimeo.com www.vimeo.com player.vimeo.com archive.org www.archive.org samplelib.com'.split())
SAMPLE = 'https://samplelib.com/lib/preview/mp4/sample-5s.mp4'

def validate_url(url):
    if not isinstance(url, str) or len(url)>2048 or not url or any(ord(c)<33 or ord(c)==127 for c in url) or '\\' in unquote(url):
        raise ValueError('Geçerli bir HTTPS bağlantısı girin.')
    decoded = unquote(url)
    if any(ord(c)<32 or ord(c)==127 for c in decoded): raise ValueError('Geçersiz bağlantı.')
    try:
        p = urlsplit(url)
        if p.scheme != 'https' or p.hostname not in HOSTS or p.netloc.lower()!=p.hostname or p.username or p.password or p.port or p.fragment:
            raise ValueError()
        if 'list' in parse_qs(p.query) or p.path.rstrip('/').endswith('/playlist'): raise ValueError()
        if p.hostname=='samplelib.com' and url != SAMPLE: raise ValueError()
    except (ValueError, UnicodeError):
        raise ValueError('Bu bağlantı desteklenmiyor. Yalnızca izin verilen HTTPS adreslerini kullanın.') from None
    return url

def global_addresses(results):
    if not results: raise ValueError('DNS sonucu yok.')
    for entry in results:
        ip = ipaddress.ip_address(entry[4][0].split('%')[0])
        if not ip.is_global or ip.is_multicast or ip.is_unspecified:
            raise ValueError('Yerel veya özel ağ erişimi engellendi.')
        if getattr(ip, 'ipv4_mapped', None) and not ip.ipv4_mapped.is_global:
            raise ValueError('Özel ağ erişimi engellendi.')
    return results
