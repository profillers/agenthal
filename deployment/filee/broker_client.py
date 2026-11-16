#!/usr/bin/python3
"""Fail-closed Filee runner shim; never executes a conversion locally."""
import json
import socket
import sys
import time

MAX_MESSAGE = 4096


class Client:
    """Only Python callers (tests) may override the production endpoint."""

    def __init__(self, *, socket_path='/run/agenthal-filee/broker.sock', timeout=100):
        self.socket_path = str(socket_path)
        self.timeout = timeout

    def run(self, args):
        try:
            if (not isinstance(args, list) or len(args) != 8
                    or any(not isinstance(arg, str) or not 0 < len(arg) <= 512
                           for arg in args)):
                raise ValueError()
            payload = json.dumps(args, ensure_ascii=True).encode('ascii') + b'\n'
            if len(payload) > MAX_MESSAGE:
                raise ValueError()
            deadline = time.monotonic() + self.timeout
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(self.timeout)
                conn.connect(self.socket_path)
                conn.sendall(payload)
                data = b''
                while b'\n' not in data:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ValueError()
                    conn.settimeout(remaining)
                    part = conn.recv(MAX_MESSAGE + 1 - len(data))
                    if not part:
                        raise ValueError()
                    data += part
                    if len(data) > MAX_MESSAGE:
                        raise ValueError()
                if not data.endswith(b'\n') or data.count(b'\n') != 1:
                    raise ValueError()
                status = json.loads(data)
                if (not isinstance(status, dict) or set(status) != {'code'}
                        or type(status['code']) is not int or not 0 <= status['code'] <= 255):
                    raise ValueError()
                return status['code']
        except (OSError, ValueError, RecursionError):
            print('Filee broker unavailable.', file=sys.stderr)
            return 69


def main():
    return Client().run(sys.argv[1:])


if __name__ == '__main__':
    raise SystemExit(main())
