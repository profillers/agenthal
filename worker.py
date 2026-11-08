"""Isolated media worker; DNS guard is defense-in-depth, not a network sandbox."""
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from security import validate_url, global_addresses

MAX_BYTES = 150*1024*1024
WORK_BYTES = 450*1024*1024
MAX_SECONDS = 1800


def child_env():
    return {k:v for k,v in os.environ.items() if k!='SITE_TOKEN' and not k.lower().endswith('_proxy')}


def tree_bytes(path):
    return sum(p.stat().st_size for p in Path(path).rglob('*') if p.is_file() and not p.is_symlink())


def run_child(command, directory, wall=300):
    process = subprocess.Popen(command, cwd=directory, env=child_env(), start_new_session=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline=time.monotonic()+wall
    try:
        while process.poll() is None:
            if time.monotonic()>=deadline: raise TimeoutError('İşlem süresi aşıldı (300 saniye).')
            if tree_bytes(directory)>WORK_BYTES: raise RuntimeError('Çalışma alanı sınırı aşıldı.')
            time.sleep(0.05)
        if process.returncode: raise RuntimeError('Medya alınamadı. Bağlantı herkese açık olmalı; platform sunucu erişimini engelliyor olabilir.')
        return process.returncode
    finally:
        try: os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        process.wait(timeout=5)


def media_filter(info, *, incomplete=False):
    if info.get('_type') in ('playlist','multi_video') or info.get('is_live') or info.get('live_status') in ('is_live','is_upcoming'):
        return 'Canlı yayın ve oynatma listeleri desteklenmiyor.'
    duration=info.get('duration')
    if duration is not None and (not math.isfinite(float(duration)) or float(duration)>MAX_SECONDS): return 'En fazla 30 dakika.'
    if (info.get('filesize') or 0)>MAX_BYTES: return 'Dosya çok büyük.'
    return None


def options(directory, fmt):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg or not shutil.which('ffprobe'): raise RuntimeError('ffmpeg ve ffprobe gerekli.')
    opts={'outtmpl':str(Path(directory)/'media.%(ext)s'), 'noplaylist':True, 'playlistend':1,
          'max_downloads':1, 'max_filesize':MAX_BYTES, 'match_filter':media_filter,
          'proxy':'', 'quiet':True, 'no_warnings':True, 'socket_timeout':15, 'retries':1,
          'fragment_retries':1, 'concurrent_fragment_downloads':1, 'cachedir':False,
          'ffmpeg_location':str(Path(ffmpeg).parent), 'hls_prefer_native':True,
          'external_downloader_args':{'ffmpeg_i':['-nostdin']}}
    if fmt=='mp3':
        opts.update(format='bestaudio/best',postprocessors=[{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':'192'}])
    else:
        opts.update(format='bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=?720][ext=mp4]/best[height<=?720]',
                    merge_output_format='mp4',postprocessors=[{'key':'FFmpegVideoConvertor','preferedformat':'mp4'}])
    return opts


def guarded_downloader(opts):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError
    class SingleVideoDL(YoutubeDL):
        def process_ie_result(self,ie_result,download=True,extra_info=None):
            if ie_result.get('_type') in ('playlist','multi_video','compat_list'):
                raise DownloadError('Oynatma listeleri desteklenmiyor.')
            return super().process_ie_result(ie_result,download=download,extra_info=extra_info)
    return SingleVideoDL(opts)


def finish_download(ydl,url):
    from yt_dlp.utils import MaxDownloadsReached
    try: ydl.download([url])
    except MaxDownloadsReached: pass  # yt-dlp raises after successfully downloading item 1.


def normalize_mp4(directory):
    source=Path(directory)/'media.mp4'
    target=Path(directory)/'render.mp4'
    if source.is_symlink() or not source.is_file(): raise ValueError('Video bulunamadı.')
    subprocess.run([shutil.which('ffmpeg'),'-nostdin','-v','error','-i',str(source),
                    '-map','0:v:0','-map','0:a:0?','-vf',"scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                    '-c:v','libx264','-preset','veryfast','-crf','24','-threads','2','-c:a','aac','-b:a','128k',
                    '-movflags','+faststart','-fs',str(MAX_BYTES),str(target)],
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                   timeout=280,check=True,env=child_env())
    target.replace(source)


def validate_output(directory, fmt):
    path=Path(directory)/('media.'+fmt)
    if path.is_symlink() or not path.is_file() or path.resolve().parent!=Path(directory).resolve(): raise ValueError('Çıktı dosyası geçersiz.')
    size=path.stat().st_size
    if not 0<size<=MAX_BYTES: raise ValueError('Dosya boyutu sınırı aşıldı.')
    probe=shutil.which('ffprobe')
    if not probe: raise ValueError('ffprobe bulunamadı.')
    try:
        result=subprocess.run([probe,'-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,timeout=15,check=True,env=child_env())
        info=json.loads(result.stdout)
        duration=float(info['format']['duration'])
        if not math.isfinite(duration) or not 0<duration<=MAX_SECONDS: raise ValueError()
        streams=info['streams']
        if fmt=='mp4':
            if 'mp4' not in info['format']['format_name'].split(','): raise ValueError()
            videos=[s for s in streams if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')]
            if not videos or any(s.get('height',100000)>720 for s in videos): raise ValueError()
        elif fmt=='mp3':
            if info['format']['format_name']!='mp3' or not any(s.get('codec_name')=='mp3' for s in streams): raise ValueError()
        else: raise ValueError()
    except (KeyError, TypeError, subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        raise ValueError('Medya doğrulaması başarısız (biçim / süre / çözünürlük).') from None
    return path


def download(url, fmt, directory):
    validate_url(url)
    run_child([sys.executable,str(Path(__file__).resolve()),url,fmt,str(Path(directory).resolve())],directory)
    return validate_output(directory,fmt)


def child_main(url, fmt, directory):
    validate_url(url)
    if fmt not in ('mp4','mp3'): raise ValueError('Biçim geçersiz.')
    try:
        import resource
        for name,limit in [('RLIMIT_AS',1024*1024*1024),('RLIMIT_FSIZE',MAX_BYTES),('RLIMIT_CPU',280),('RLIMIT_NOFILE',128),('RLIMIT_CORE',0)]:
            resource.setrlimit(getattr(resource,name),(limit,limit))
    except (ImportError, ValueError, OSError): pass
    original=socket.getaddrinfo
    def guarded(host,port,*a,**kw): return global_addresses(original(host,port,*a,**kw))
    socket.getaddrinfo=guarded
    with guarded_downloader(options(directory,fmt)) as ydl:
        finish_download(ydl,url)
    if fmt=='mp4': normalize_mp4(directory)
    validate_output(directory,fmt)


if __name__=='__main__':
    try: child_main(*sys.argv[1:])
    except Exception: sys.exit(1)
