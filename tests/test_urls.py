import importlib
import pytest

BAD=['http://youtube.com/x','https://evil.youtube.com/x','https://youtube.com.evil.test/x','https://user@youtube.com/x','https://youtube.com:443/x','https://127.0.0.1/x','https://[::1]/x','https://youtube.com\\@evil.test/x','https://youtube.com/\nx','https://youtube.com./x','https://youtube.com/playlist?list=x','https://youtube.com/watch?v=x&list=y','https://samplelib.com/other.mp4']

def test_url_slice():
    assert importlib.util.find_spec('security') is not None, 'URL security missing'
    from security import validate_url, global_addresses
    for url in BAD:
        with pytest.raises(ValueError): validate_url(url)
    for host in ['youtube.com','www.youtube.com','m.youtube.com','youtu.be','instagram.com','www.instagram.com','facebook.com','www.facebook.com','m.facebook.com','fb.watch','tiktok.com','www.tiktok.com','vm.tiktok.com','vt.tiktok.com','vimeo.com','www.vimeo.com','player.vimeo.com','archive.org','www.archive.org']:
        assert validate_url('https://'+host+'/video')
    assert validate_url('https://samplelib.com/lib/preview/mp4/sample-5s.mp4')
    for ip in ['127.0.0.1','10.0.0.1','169.254.169.254','::1','::ffff:127.0.0.1','0.0.0.0','224.0.0.1']:
        with pytest.raises(ValueError): global_addresses([(2,1,6,'',(ip,443))])
    assert global_addresses([(2,1,6,'',('8.8.8.8',443))])
