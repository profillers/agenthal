import importlib
import shutil
import subprocess
import pytest

def test_unknown_height_and_conversion(tmp_path):
    import worker
    assert hasattr(worker,'finish_download'), 'final bounded conversion missing'
    from yt_dlp.utils import MaxDownloadsReached
    class YDL:
        def download(self,urls): raise MaxDownloadsReached()
    # yt-dlp emits MaxDownloadsReached *after* a successful first download.
    worker.finish_download(YDL(),'https://samplelib.com/lib/preview/mp4/sample-5s.mp4')
    assert 'height<=?720' in worker.options(tmp_path,'mp4')['format']
    source=tmp_path/'media.mp4'
    subprocess.run([shutil.which('ffmpeg'),'-v','error','-f','lavfi','-i','color=size=1440x1080:rate=1','-t','1','-c:v','mpeg4',str(source)],check=True,timeout=15)
    with pytest.raises(ValueError): worker.validate_output(tmp_path,'mp4')
    worker.normalize_mp4(tmp_path)
    assert worker.validate_output(tmp_path,'mp4')==source
