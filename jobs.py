import atexit
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import threading
import time
from uuid import UUID, uuid4
from worker import download, tree_bytes, WORK_BYTES, MAX_BYTES

TTL=3600
MAX_RECORDS=12
TOTAL_BYTES=12*MAX_BYTES+2*WORK_BYTES

def valid_id(value):
    try: return str(UUID(value,version=4))==value and UUID(value).version==4
    except (ValueError,TypeError,AttributeError): return False


class Jobs:
    def __init__(self,directory):
        self.root=Path(directory).resolve()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        os.chmod(self.root,0o700)
        self.lock=threading.RLock()
        self.records={}
        self.runner=download
        self.pool=ThreadPoolExecutor(max_workers=2,thread_name_prefix='cep')
        self.stop=threading.Event()
        # Single-process ownership is mandatory. Never run multiple instances on this directory.
        for index,path in enumerate(self.root.iterdir()):
            if index>=128: raise RuntimeError('Başlangıç temizliği sınırı aşıldı; veri dizinini inceleyin.')
            if valid_id(path.name) and path.is_dir() and not path.is_symlink(): shutil.rmtree(path)
        self.thread=threading.Thread(target=self._janitor,daemon=True,name='ttl-cleanup')
        self.thread.start()
        atexit.register(self.close)

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=True,cancel_futures=True)

    def _janitor(self):
        while not self.stop.wait(60): self.cleanup()

    def cleanup(self,now=None):
        now=time.time() if now is None else now
        with self.lock:
            for ident,record in list(self.records.items()):
                if record['status'] in ('ready','error') and now-record['finished']>=TTL:
                    shutil.rmtree(self.root/ident,ignore_errors=True)
                    del self.records[ident]

    def submit(self,url,fmt):
        self.cleanup()
        with self.lock:
            # Reserve the maximum scratch space before admitting another job.
            pending=sum(r['status'] in ('queued','running') for r in self.records.values())
            if len(self.records)>=MAX_RECORDS or tree_bytes(self.root)+min(2,pending+1)*WORK_BYTES>TOTAL_BYTES:
                raise OverflowError('İş sınırına ulaşıldı. Dosyaların süresi dolunca yeniden deneyin.')
            ident=str(uuid4()); folder=self.root/ident
            folder.mkdir(mode=0o700)
            self.records[ident]={'id':ident,'status':'queued','format':fmt,'created':time.time()}
            self.pool.submit(self._run,ident,url,fmt)
            return ident

    def _run(self,ident,url,fmt):
        folder=self.root/ident
        with self.lock: self.records[ident]['status']='running'
        try:
            path=self.runner(url,fmt,folder)
            # Always validate independently of runner implementation.
            from worker import validate_output
            checked=validate_output(folder,fmt)
            if Path(path)!=checked: raise ValueError('Çıktı yolu geçersiz.')
            for candidate in folder.iterdir():
                if candidate!=checked:
                    if candidate.is_dir() and not candidate.is_symlink(): shutil.rmtree(candidate)
                    else: candidate.unlink()
            with self.lock: self.records[ident].update(status='ready',finished=time.time())
        except Exception as exc:
            shutil.rmtree(folder,ignore_errors=True)
            message='İşlem süresi aşıldı (300 saniye).' if isinstance(exc,TimeoutError) else 'Medya hazırlanamadı. Bağlantıyı ve platform erişimini kontrol edin; özel içerik, canlı yayın veya uzun/büyük dosyalar desteklenmez.'
            with self.lock: self.records[ident].update(status='error',error=message,finished=time.time())

    def get(self,ident):
        self.cleanup()
        if not valid_id(ident): return None
        with self.lock:
            record=self.records.get(ident)
            if not record: return None
            public={k:v for k,v in record.items() if k in ('id','status','format','error')}
            if record['status']=='ready': public['download_url']='/download/'+ident
            return public
