#!/usr/bin/python3
"""Serial, private IPC bridge to the fixed Filee sandbox launcher."""
import json
import os
from pathlib import Path
import select
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from uuid import UUID

MAX_MESSAGE = 4096
PAIRS = {
    'png': {'jpg', 'webp', 'pdf'}, 'jpg': {'png', 'webp', 'pdf'},
    'jpeg': {'png', 'jpg', 'webp', 'pdf'}, 'webp': {'png', 'jpg', 'pdf'},
    'pdf': {'png', 'jpg'}, 'mp4': {'mp3'}, 'wav': {'mp3'}, 'mp3': {'wav'},
}


class Broker:
    """Path overrides are for local tests, never accepted over IPC or CLI."""

    def __init__(self, *, socket_path='/run/agenthal-filee/broker.sock',
                 root='/var/lib/agenthal/filee',
                 runner='/usr/local/libexec/agenthal-filee',
                 read_timeout=5, conversion_timeout=90):
        self.socket_path = Path(socket_path)
        self.root = Path(root)
        self.runner = str(runner)
        self.read_timeout = read_timeout
        self.conversion_timeout = conversion_timeout
        self.stopping = threading.Event()

    def stop(self):
        self.stopping.set()

    def validate(self, args):
        if (not isinstance(args, list) or len(args) != 8
                or any(not isinstance(x, str) or not 0 < len(x) <= 512
                       or any(ord(c) < 32 for c in x) for x in args)):
            raise ValueError()
        directory, command, source, to_flag, target, out_flag, output, json_flag = args
        path = Path(directory)
        identity = UUID(path.name)
        if (identity.version != 4 or str(identity) != path.name
                or directory != str(self.root / path.name)
                or path.resolve(strict=True) != path or path.is_symlink()
                or not path.is_dir() or path.stat().st_uid != os.geteuid()
                or (command, to_flag, out_flag, output, json_flag)
                != ('convert', '--to', '-o', 'output', '--json')):
            raise ValueError()
        ext = source.removeprefix('input.')
        if source != 'input.' + ext or ext not in PAIRS or target not in PAIRS[ext]:
            raise ValueError()
        info = (path / source).lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 20 * 1024 * 1024:
            raise ValueError()
        dest = path / 'output'
        if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
            raise ValueError()

    def read_request(self, conn):
        credentials = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                      struct.calcsize('3i'))
        if struct.unpack('3i', credentials)[1] != os.geteuid():
            raise ValueError()
        deadline = time.monotonic() + self.read_timeout
        data = b''
        while not self.stopping.is_set():
            if time.monotonic() >= deadline:
                raise ValueError()
            if not select.select([conn], [], [], min(0.05, max(0, deadline - time.monotonic())))[0]:
                continue
            part = conn.recv(MAX_MESSAGE + 1 - len(data))
            if not part:
                raise ValueError()
            data += part
            if len(data) > MAX_MESSAGE:
                raise ValueError()
            if b'\n' in data:
                if not data.endswith(b'\n') or data.count(b'\n') != 1:
                    raise ValueError()
                args = json.loads(data)
                self.validate(args)
                return args
        raise ValueError()

    def handle(self, conn):
        try:
            args = self.read_request(conn)
            proc = subprocess.Popen([self.runner] + args, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
                                    start_new_session=True)
            try:
                deadline = time.monotonic() + self.conversion_timeout
                while True:
                    if self.stopping.is_set() or time.monotonic() >= deadline:
                        code = 124
                        break
                    if select.select([conn], [], [], 0.05)[0]:
                        # No second request or half-close is valid while running.
                        code = 64
                        break
                    status = proc.poll()
                    if status is not None:
                        code = status if status >= 0 else 128 - status
                        break
            finally:
                # Also remove descendants left behind after a successful leader exit.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
        except (OSError, ValueError, RecursionError):
            code = 64
        try:
            conn.settimeout(0.2)
            conn.sendall(json.dumps({'code': code}).encode() + b'\n')
        except OSError:
            pass

    def serve_forever(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(self.socket_path))
            os.chmod(self.socket_path, 0o600)
            listener.listen(8)
            listener.settimeout(0.05)
            try:
                while not self.stopping.is_set():
                    try:
                        conn, _ = listener.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        self.handle(conn)
            finally:
                self.socket_path.unlink()


def main():
    if len(sys.argv) != 1:
        return 64
    broker = Broker()
    def shutdown(_signum, _frame):
        broker.stop()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        broker.serve_forever()
    except OSError:
        print('Filee broker unavailable.', file=sys.stderr)
        return 69
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
