"""Serial Filee job execution. Never call the desktop/CLI binary directly."""
import os
import hashlib
from pathlib import Path
import subprocess
import signal
import stat
import time
import re
import shutil
import warnings
from werkzeug.exceptions import RequestEntityTooLarge
from PIL import Image
from queue import Queue, Empty
from threading import RLock, Thread, Event, BoundedSemaphore
from contextlib import contextmanager
import uuid

FORMATS: dict[str, tuple[str, ...]] = {
    'png': ('jpg', 'webp', 'pdf'),
    'jpg': ('png', 'webp', 'pdf'),
    'jpeg': ('png', 'webp', 'pdf'),
    'webp': ('png', 'jpg', 'pdf'),
}
FORMATS['mp4'] = ('mp3',)
MAX_PIXELS = 16_000_000


def validate_input(path, extension):
    with open(path, 'rb') as stream:
        validate_format(stream, extension)


def validate_format(stream, extension):
    stream.seek(0)
    head = stream.read(32)
    stream.seek(0)
    if extension == 'mp4':
        if len(head) < 16 or head[4:8] != b'ftyp' or head[8:12] not in (b'isom', b'iso2', b'mp41', b'mp42', b'avc1', b'M4V '):
            raise ValueError()
        return
    if extension == 'pdf':
        if not re.match(rb'%PDF-(?:1\.[0-7]|2\.0)', head):
            raise ValueError()
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - 1024))
        if b'%%EOF' not in stream.read(1024):
            raise ValueError()
        return
    if extension == 'mp3':
        if not (len(head) >= 10 and (head.startswith(b'ID3') or (head[0] == 255 and head[1] & 0xe0 == 0xe0))):
            raise ValueError()
        return
    expected = {'png': 'PNG', 'jpg': 'JPEG', 'jpeg': 'JPEG', 'webp': 'WEBP'}[extension]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(stream, formats=[expected]) as image:
                if image.format != expected or image.width * image.height > MAX_PIXELS or getattr(image, 'n_frames', 1) != 1:
                    raise ValueError()
                image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        # Pillow uses SyntaxError for malformed PNG chunks (including IDAT CRCs).
        # Normalize parser failures here for uploads, runner output and downloads.
        raise ValueError() from None


class FileeJobs:
    def __init__(self, root, runner):
        self.root = Path(root).absolute()
        self.runner = runner
        self.lock = RLock()
        self.records = {}
        self.queue = Queue(maxsize=4)
        self.upload_gate = BoundedSemaphore(1)
        self.stop = Event()
        self.worker = None
        self.clock = time.time
        self.janitor_interval = 30
        self.janitor = None
        self.timeout = 90
        self.max_job_bytes = 100 * 1024 * 1024
        self.max_entries = 16
        self.max_output_bytes = 50 * 1024 * 1024
        self.max_total_bytes = 400 * 1024 * 1024
        self.storage_error = False
        if self.root.exists() or self.root.is_symlink():
            try:
                self._verify_root()
                orphans = self._root_entries()
                for path in orphans:
                    if not path.is_symlink():
                        self._measure(path, allow_links=True)
                for path in orphans:
                    self._remove(path)
            except (OSError, ValueError, RuntimeError):
                self.storage_error = True

    def _verify_root(self):
        metadata = self.root.lstat()
        if (not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.geteuid()
                or metadata.st_mode & 0o077 or self.root.resolve() != self.root):
            raise RuntimeError()

    def _root_entries(self):
        paths = []
        with os.scandir(self.root) as entries:
            for entry in entries:
                if len(paths) >= 16 or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}', entry.name):
                    raise RuntimeError()
                paths.append(Path(entry.path))
        return paths

    def _remove(self, path):
        rootfd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                metadata = os.stat(path.name, dir_fd=rootfd, follow_symlinks=False)
            except FileNotFoundError:
                return
            if stat.S_ISDIR(metadata.st_mode):
                shutil.rmtree(path.name, dir_fd=rootfd)
            else:
                os.unlink(path.name, dir_fd=rootfd)
        finally:
            os.close(rootfd)

    def open_output(self, ident):
        """Open the exact expected regular file, validating that same descriptor."""
        target = self.records[ident]['target']
        self._measure(self.root / ident)
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        rootfd = os.open(self.root, directory_flags)
        try:
            jobfd = os.open(ident, directory_flags, dir_fd=rootfd)
            try:
                outputfd = os.open('output', directory_flags, dir_fd=jobfd)
                try:
                    expected = 'input.' + target
                    with os.scandir(outputfd) as entries:
                        names = []
                        for entry in entries:
                            names.append(entry.name)
                            if len(names) > 1:
                                raise ValueError()
                    if names != [expected]:
                        raise ValueError()
                    fd = os.open(expected, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=outputfd)
                finally:
                    os.close(outputfd)
            finally:
                os.close(jobfd)
        finally:
            os.close(rootfd)
        # Keep kernel and Python offsets identical for Gunicorn's sendfile path.
        stream = os.fdopen(fd, 'rb', buffering=0)
        try:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or not 0 < metadata.st_size <= self.max_output_bytes:
                raise ValueError()
            validate_format(stream, target)
            stream.seek(0)
            return stream
        except (OSError, ValueError, Warning):
            stream.close()
            raise ValueError() from None

    def _measure(self, directory, allow_links=False):
        """Bounded fd-relative traversal: a parser cannot race a symlink into a scan."""
        total = count = 0
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

        def walk(fd, depth):
            nonlocal total, count
            with os.scandir(fd) as entries:
                for entry in entries:
                    count += 1
                    if count > self.max_entries:
                        raise ValueError()
                    metadata = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(metadata.st_mode):
                        if depth >= 6:
                            raise ValueError()
                        child = os.open(entry.name, flags, dir_fd=fd)
                        try:
                            walk(child, depth + 1)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1:
                        total += max(metadata.st_size, metadata.st_blocks * 512)
                        if total > self.max_job_bytes:
                            raise ValueError()
                    elif allow_links and stat.S_ISLNK(metadata.st_mode):
                        continue
                    else:
                        raise ValueError()
        rootfd = os.open(self.root, flags)
        try:
            jobfd = os.open(directory.name, flags, dir_fd=rootfd)
            try:
                walk(jobfd, 0)
            finally:
                os.close(jobfd)
        finally:
            os.close(rootfd)
        return total

    @staticmethod
    def _kill(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()

    def cleanup(self):
        with self.lock:
            if self.storage_error or not self.records:
                return
            try:
                self._verify_root()
                for ident, record in list(self.records.items()):
                    if record['status'] not in ('queued', 'running') and self.clock() - record['created'] >= 3600:
                        self._remove(self.root / ident)
                        del self.records[ident]
            except (OSError, RuntimeError):
                self.storage_error = True

    def _janitor(self):
        while not self.stop.wait(self.janitor_interval):
            self.cleanup()

    def close(self):
        self.stop.set()
        if self.janitor:
            self.janitor.join(timeout=2)
        if self.worker:
            self.worker.join(timeout=2)

    def _work(self):
        while not self.stop.is_set():
            try:
                ident = self.queue.get(timeout=.1)
            except Empty:
                continue
            self._run(ident)
            self.queue.task_done()

    @contextmanager
    def admission(self):
        if not self.upload_gate.acquire(blocking=False):
            raise OverflowError()
        try:
            with self.lock:
                self.cleanup()
                if self.storage_error or self.stop.is_set():
                    raise RuntimeError()
                if len(self.records) >= 4:
                    raise OverflowError()
            yield
        finally:
            self.upload_gate.release()

    def submit(self, owner, upload, target):
        runner = Path(self.runner())
        if not runner.is_absolute() or not runner.is_file() or not os.access(runner, os.X_OK):
            raise RuntimeError()
        filename = upload.filename or ''
        extension = filename.rsplit('.', 1)[-1].lower()
        if (not filename or len(filename) > 255 or ':' in filename or '\\' in filename
                or any(ord(c) < 32 for c in filename) or extension not in FORMATS or target not in FORMATS[extension]):
            raise ValueError()
        with self.lock:
            if self.storage_error:
                raise RuntimeError()
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._verify_root()
            if any(path.name not in self.records for path in self._root_entries()):
                raise RuntimeError()
            self.cleanup()
            if (len(self.records) >= 4 or (len(self.records) + 1) * self.max_job_bytes > self.max_total_bytes
                    or shutil.disk_usage(self.root).free < self.max_job_bytes + 64 * 1024 * 1024):
                raise OverflowError()
            ident = str(uuid.uuid4())
            directory = self.root / ident
            directory.mkdir(mode=0o700)
            try:
                with open(directory / ('input.' + extension), 'xb') as destination:
                    size = 0
                    digest = hashlib.sha256()
                    while chunk := upload.stream.read(65536):
                        size += len(chunk)
                        if size > 20 * 1024 * 1024:
                            raise RequestEntityTooLarge()
                        destination.write(chunk)
                        digest.update(chunk)
                validate_input(directory / ('input.' + extension), extension)
                record = dict(id=ident, owner=owner, status='queued', target=target, extension=extension,
                              created=self.clock(), source_size=size, source_hash=digest.hexdigest())
                self.records[ident] = record
            except (OSError, ValueError, Warning):
                raise ValueError() from None
            finally:
                # Even unexpected exceptions or interrupts must not leave an
                # unregistered workspace that blocks every subsequent upload.
                if ident not in self.records:
                    self._remove(directory)
            if self.worker is None:
                self.worker = Thread(target=self._work, daemon=True, name='filee-worker')
                self.worker.start()
                self.janitor = Thread(target=self._janitor, daemon=True, name='filee-janitor')
                self.janitor.start()
            self.queue.put_nowait(ident)
            return ident

    def _run(self, ident):
        with self.lock:
            record = self.records[ident]
            record['status'] = 'running'
        directory = self.root / ident
        try:
            process = subprocess.Popen([self.runner(), str(directory), 'convert', 'input.' + record['extension'],
                                        '--to', record['target'], '-o', 'output', '--json'],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'})
            try:
                deadline = time.monotonic() + self.timeout
                while process.poll() is None:
                    self._measure(directory)
                    if self.stop.wait(.05) or time.monotonic() > deadline:
                        raise ValueError()
                if process.returncode != 0:
                    raise ValueError()
            finally:
                self._kill(process)  # Also terminate children left behind by an exited runner.
            self._measure(directory)
            fd = os.open(directory / ('input.' + record['extension']), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as stream:
                metadata = os.fstat(stream.fileno())
                if (not stat.S_ISREG(metadata.st_mode) or metadata.st_size != record['source_size']
                        or hashlib.file_digest(stream, 'sha256').hexdigest() != record['source_hash']):
                    raise ValueError()
            with self.open_output(ident):
                pass
            with self.lock:
                record['status'] = 'ready'
        except (OSError, ValueError, Warning, subprocess.SubprocessError):
            with self.lock:
                try:
                    self._verify_root()
                    self._remove(directory)
                except (OSError, RuntimeError):
                    self.storage_error = True
                record['status'] = 'error'

    def get(self, ident, owner):
        with self.lock:
            self.cleanup()
            record = self.records.get(ident)
            if self.storage_error or not owner or not record or record['owner'] != owner:
                return None
            result = {key: record[key] for key in ('id', 'status', 'target')}
            if record['status'] == 'ready':
                result['download_url'] = '/api/filee/download/' + ident
            if record['status'] == 'error':
                result['error'] = 'Dosya dönüştürülemedi.'
            return result
