import pytest

def test_playlist_rejected_before_any_entry(tmp_path):
    import worker
    assert hasattr(worker,'guarded_downloader'), 'extractor playlists not blocked'
    from yt_dlp.utils import DownloadError
    with worker.guarded_downloader(worker.options(tmp_path,'mp4')) as ydl:
        for kind in ['playlist','multi_video']:
            with pytest.raises(DownloadError,match='listeleri'):
                ydl.process_ie_result({'_type':kind,'id':'test','entries':[]},download=True)
