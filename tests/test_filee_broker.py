"""Local IPC contract tests: the executable is a fake, never real Filee."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    path = ROOT / 'deployment/filee' / (name + '.py')
    assert path.exists(), 'Missing Filee IPC implementation: ' + name
    spec = importlib.util.spec_from_file_location('test_filee_' + name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wait_until(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    assert predicate(), 'Timed out waiting for test process state'


@pytest.fixture
def ipc(tmp_path, monkeypatch):
    module = load('broker')
    root = tmp_path / 'jobs'
    root.mkdir()
    job = root / str(uuid.uuid4())
    job.mkdir(mode=0o700)
    (job / 'input.png').write_bytes(b'fake-test-input')
    runner = tmp_path / 'fake-sandbox-runner'
    runner.write_text('#!/usr/bin/python3\nimport json,os,pathlib,sys\np=pathlib.Path(sys.argv[1])\n(p/"observed").write_text(json.dumps({"args":sys.argv[1:],"env":dict(os.environ)}))\nsys.exit(7)\n')
    runner.chmod(0o700)
    monkeypatch.setenv('SITE_TOKEN', 'synthetic-not-for-child')
    broker = module.Broker(socket_path=tmp_path / 'broker.sock', root=root,
                           runner=runner, read_timeout=0.2, conversion_timeout=2)
    errors = []
    def serve():
        try:
            broker.serve_forever()
        except BaseException as exc:
            errors.append(exc)
    thread = threading.Thread(target=serve)
    thread.start()
    wait_until(lambda: broker.socket_path.exists() or errors)
    assert not errors
    args = [str(job), 'convert', 'input.png', '--to', 'webp', '-o', 'output', '--json']
    yield broker, args, job, runner
    broker.stop()
    thread.join(4)
    assert not thread.is_alive()
    assert not errors


def request(broker, payload):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(3)
        sock.connect(str(broker.socket_path))
        sock.sendall(payload)
        data = b''
        while not data.endswith(b'\n'):
            part = sock.recv(4096)
            if not part:
                break
            data += part
        return json.loads(data)


def test_exact_arguments_clean_environment_and_result(ipc):
    broker, args, job, _ = ipc
    result = request(broker, json.dumps(args).encode() + b'\n')
    assert result == {'code': 7}
    observed = json.loads((job / 'observed').read_text())
    assert observed['args'] == args
    assert observed['env'] == {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    assert broker.socket_path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize('attack', [
    'json', 'oversize', 'partial', 'extra', 'outside', 'alias', 'uuid',
    'pair', 'source_path', 'symlink_input', 'directory_input', 'empty_input',
    'huge_input', 'symlink_job', 'symlink_output', 'wrong_flags', 'nonstring',
    'nul', 'long_string', 'second_line', 'object', 'wrong_owner', 'peer',
])
def test_invalid_requests_fail_closed_and_server_recovers(ipc, monkeypatch, attack):
    broker, args, job, _ = ipc
    if attack == 'extra': args.append('--watch')
    if attack == 'outside': args[0] = '/etc'
    if attack == 'alias': args[0] = str(job.parent) + '/./' + job.name
    if attack == 'uuid':
        renamed = job.with_name(str(uuid.uuid1()))
        job.rename(renamed)
        args[0] = str(renamed)
    if attack == 'pair': args[4] = 'html'
    if attack == 'source_path': args[2] = '../input.png'
    if attack in ('symlink_input', 'directory_input', 'empty_input', 'huge_input'):
        src = job / 'input.png'
        src.unlink()
        if attack == 'symlink_input': src.symlink_to('/etc/passwd')
        if attack == 'directory_input': src.mkdir()
        if attack == 'empty_input': src.touch()
        if attack == 'huge_input':
            with src.open('wb') as stream: stream.truncate(20 * 1024 * 1024 + 1)
    if attack == 'symlink_job':
        link = job.parent / str(uuid.uuid4())
        link.symlink_to(job, target_is_directory=True)
        args[0] = str(link)
    if attack == 'symlink_output': (job / 'output').symlink_to('/etc')
    if attack == 'wrong_flags': args[1] = 'exec'
    if attack == 'nonstring': args[2] = 5
    if attack == 'nul': args[2] = 'input.png\x00'
    if attack == 'long_string': args[2] = 'x' * 513
    if attack == 'wrong_owner':
        original = type(job).stat
        def changed(path, *a, **kw):
            result = original(path, *a, **kw)
            if path == job:
                values = list(result)
                values[4] = os.geteuid() + 1
                return os.stat_result(values)
            return result
        monkeypatch.setattr(type(job), 'stat', changed)
    if attack == 'peer':
        module = load('broker')
        monkeypatch.setattr(module.os, 'geteuid', lambda: 999999)
    payload = json.dumps(args).encode() + b'\n'
    if attack == 'json': payload = b'not-json\n'
    if attack == 'oversize': payload = b' ' * 4097 + b'\n'
    if attack == 'partial': payload = b'["incomplete"'
    if attack == 'second_line': payload += b'[]\n'
    if attack == 'object': payload = b'{}\n'
    if attack == 'peer':
        # Authentication happens before reading: do not race a send against rejection.
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(3)
            conn.connect(str(broker.socket_path))
            assert json.loads(conn.recv(4096)) == {'code': 64}
    else:
        assert request(broker, payload) == {'code': 64}
    assert not (job / 'observed').exists()
    monkeypatch.undo()
    assert request(broker, b'broken\n') == {'code': 64}


def test_existing_socket_is_not_removed_or_replaced(ipc):
    broker, _, _, _ = ipc
    module = load('broker')
    inode = broker.socket_path.stat().st_ino
    with pytest.raises(OSError):
        module.Broker(socket_path=broker.socket_path).serve_forever()
    assert broker.socket_path.stat().st_ino == inode
    assert request(broker, b'broken\n') == {'code': 64}


def process_stopped(pid):
    try:
        return Path('/proc', str(pid), 'stat').read_text().split()[2] == 'Z'
    except FileNotFoundError:
        return True


def sleeping_runner(runner):
    runner.write_text('''#!/usr/bin/python3
import json,os,pathlib,sys,time
p=pathlib.Path(sys.argv[1])
child=os.fork()
if child == 0:
    time.sleep(30)
    os._exit(0)
(p/'pids.pending').write_text(json.dumps([os.getpid(),child]))
(p/'pids.pending').replace(p/'pids')
time.sleep(30)
''')


@pytest.mark.parametrize('reason', ['disconnect', 'timeout', 'stop'])
def test_process_group_is_killed_and_leader_reaped(ipc, reason):
    broker, args, job, runner = ipc
    sleeping_runner(runner)
    broker.conversion_timeout = 0.3 if reason == 'timeout' else 2
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(3)
        conn.connect(str(broker.socket_path))
        conn.sendall(json.dumps(args).encode() + b'\n')
        wait_until(lambda: (job / 'pids').exists())
        pids = json.loads((job / 'pids').read_text())
        if reason == 'disconnect': conn.close()
        if reason == 'stop': broker.stop()
        if reason == 'timeout': assert json.loads(conn.recv(4096)) == {'code': 124}
        wait_until(lambda: all(process_stopped(pid) for pid in pids))
    with pytest.raises(ChildProcessError):
        os.waitpid(pids[0], os.WNOHANG)
    if reason != 'stop':
        runner.write_text('#!/usr/bin/python3\nraise SystemExit(0)\n')
        assert request(broker, json.dumps(args).encode() + b'\n') == {'code': 0}


def test_concurrent_requests_are_serial(ipc):
    broker, args, job, runner = ipc
    runner.write_text('''#!/usr/bin/python3
import pathlib,sys,time
p=pathlib.Path(sys.argv[1])/'events'
with p.open('a') as f: f.write('start\\n')
time.sleep(0.12)
with p.open('a') as f: f.write('end\\n')
''')
    results = []
    threads = [threading.Thread(target=lambda: results.append(
        request(broker, json.dumps(args).encode() + b'\n'))) for _ in range(3)]
    for thread in threads: thread.start()
    for thread in threads: thread.join(4)
    assert results == [{'code': 0}] * 3
    assert (job / 'events').read_text().splitlines() == ['start', 'end'] * 3


def test_client_forwards_exact_argv_and_exit_code(ipc):
    broker, args, _, _ = ipc
    client = load('broker_client').Client(socket_path=broker.socket_path, timeout=1)
    assert client.run(args) == 7


@pytest.mark.parametrize('response', [b'', b'bad\n', b'{}\n', b'{"code":true}\n',
    b'{"code":-1}\n', b'{"code":256}\n', b'{"code":0,"extra":1}\n',
    b'x' * 4097, b'{"code":0}\n{}\n', b'partial', b'{"code":0}'])
def test_client_transport_and_protocol_errors_are_closed(tmp_path, response, capsys):
    module = load('broker_client')
    path = tmp_path / 'fake.sock'
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen(1)
        def fake_server():
            with listener.accept()[0] as conn:
                conn.recv(4096)
                conn.sendall(response)
        thread = threading.Thread(target=fake_server)
        thread.start()
        assert module.Client(socket_path=path, timeout=0.2).run(['x'] * 8) == 69
        thread.join(2)
        assert not thread.is_alive()
    assert capsys.readouterr().err == 'Filee broker unavailable.\n'


def test_client_missing_socket_fails_without_fallback(tmp_path):
    module = load('broker_client')
    assert module.Client(socket_path=tmp_path / 'missing').run(['x'] * 8) == 69


def test_client_response_timeout(tmp_path):
    module = load('broker_client')
    path = tmp_path / 'fake.sock'
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen(1)
        def slow_server():
            with listener.accept()[0] as conn:
                conn.recv(4096)
                time.sleep(0.2)
        thread = threading.Thread(target=slow_server)
        thread.start()
        assert module.Client(socket_path=path, timeout=0.05).run(['x'] * 8) == 69
        thread.join(2)


def test_broker_entrypoint_rejects_configuration_arguments(monkeypatch):
    module = load('broker')
    monkeypatch.setattr(sys, 'argv', ['broker.py', '/arbitrary/executable'])
    assert hasattr(module, 'main'), 'Missing production broker entrypoint'
    assert module.main() == 64


def test_sigterm_stops_active_conversion_and_descendants(tmp_path):
    module_path = ROOT / 'deployment/filee/broker.py'
    root = tmp_path / 'jobs'
    root.mkdir()
    job = root / str(uuid.uuid4())
    job.mkdir()
    (job / 'input.png').write_bytes(b'fake')
    runner = tmp_path / 'fake-runner'
    sleeping_runner(runner)
    runner.chmod(0o700)
    sockpath = tmp_path / 'broker.sock'
    script = f"""
import importlib.util,sys
s=importlib.util.spec_from_file_location('broker', {str(module_path)!r})
m=importlib.util.module_from_spec(s)
s.loader.exec_module(m)
b=m.Broker(socket_path={str(sockpath)!r},root={str(root)!r},runner={str(runner)!r})
m.Broker=lambda:b
sys.argv=['broker.py']
raise SystemExit(m.main())
"""
    with subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as server:
        try:
            wait_until(lambda: sockpath.exists() or server.poll() is not None)
            assert server.poll() is None
            args = [str(job), 'convert', 'input.png', '--to', 'webp', '-o', 'output', '--json']
            with socket.socket(socket.AF_UNIX) as conn:
                # bind() creates the inode before listen(); wait for actual readiness.
                wait_until(lambda: conn.connect_ex(str(sockpath)) == 0)
                conn.sendall(json.dumps(args).encode() + b'\n')
                wait_until(lambda: (job / 'pids').exists())
                pids = json.loads((job / 'pids').read_text())
                server.terminate()
                assert server.wait(timeout=3) == 0
                wait_until(lambda: all(process_stopped(pid) for pid in pids))
                assert not sockpath.exists()
        finally:
            if server.poll() is None:
                server.kill()


def test_worker_unit_preserves_isolation_without_proc_masking():
    path = ROOT / 'deployment/filee/agenthal-filee-worker.service'
    assert path.exists(), 'Missing dedicated worker unit'
    settings = dict(line.split('=', 1) for line in path.read_text().splitlines()
                    if '=' in line and not line.startswith('#'))
    expected = {
        'User': 'agenthal', 'Group': 'agenthal', 'UMask': '0077',
        'ExecStart': '/usr/bin/python3 /usr/local/libexec/agenthal-filee-broker.py',
        'RuntimeDirectory': 'agenthal-filee', 'RuntimeDirectoryMode': '0700',
        'NoNewPrivileges': 'yes', 'ProtectSystem': 'strict', 'ProtectHome': 'yes',
        'PrivateTmp': 'yes', 'CapabilityBoundingSet': '',
        'ReadWritePaths': '/var/lib/agenthal/filee',
        'MemoryMax': '600M', 'CPUQuota': '90%', 'TasksMax': '96',
        'LimitNOFILE': '1024', 'ProtectControlGroups': 'yes',
        'RestrictSUIDSGID': 'yes', 'KillMode': 'control-group',
        'RestrictAddressFamilies': 'AF_UNIX AF_INET AF_INET6 AF_NETLINK',
    }
    for key, value in expected.items(): assert settings[key] == value
    assert 'EnvironmentFile' not in settings
    assert 'ProtectKernelTunables' not in settings
    assert 'ProtectKernelModules' not in settings


def test_disconnect_during_request_does_not_stop_server(ipc):
    broker, args, _, _ = ipc
    with socket.socket(socket.AF_UNIX) as conn:
        conn.connect(str(broker.socket_path))
        conn.sendall(b'["unfinished')
    assert request(broker, json.dumps(args).encode() + b'\n') == {'code': 7}


def test_noisy_child_cannot_fill_a_pipe(ipc):
    broker, args, _, runner = ipc
    runner.write_text("#!/usr/bin/python3\nimport os\nfor _ in range(256):\n os.write(1,b'x'*65536)\n os.write(2,b'x'*65536)\n")
    assert request(broker, json.dumps(args).encode() + b'\n') == {'code': 0}


def test_successful_leader_cannot_leave_descendants(ipc):
    broker, args, job, runner = ipc
    runner.write_text("""#!/usr/bin/python3
import json,os,pathlib,sys,time
child=os.fork()
if child == 0:
    time.sleep(30)
    os._exit(0)
(pathlib.Path(sys.argv[1])/'pids').write_text(json.dumps([os.getpid(),child]))
""")
    assert request(broker, json.dumps(args).encode() + b'\n') == {'code': 0}
    pids = json.loads((job / 'pids').read_text())
    wait_until(lambda: all(process_stopped(pid) for pid in pids))


@pytest.mark.parametrize('args', [[], ['x'] * 9, [3] * 8, ['x' * 513] * 8])
def test_client_rejects_invalid_local_arguments(tmp_path, args, capsys):
    module = load('broker_client')
    assert module.Client(socket_path=tmp_path / 'missing').run(args) == 69
    assert capsys.readouterr().err == 'Filee broker unavailable.\n'


def test_signal_exit_has_shell_compatible_status(ipc):
    broker, args, _, runner = ipc
    runner.write_text('#!/usr/bin/python3\nimport os,signal\nos.kill(os.getpid(),signal.SIGTERM)\n')
    assert load('broker_client').Client(socket_path=broker.socket_path).run(args) == 143
