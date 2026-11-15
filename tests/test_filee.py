"""Filee adaptation: deterministic fake runner, never a claim of real conversion."""
import io
import json
import time
from pathlib import Path

import pytest
from PIL import Image

HEADERS = {'X-AgentHAL': '1', 'Origin': 'http://localhost', 'Sec-Fetch-Site': 'same-origin'}
TOKEN = 'synthetic-Filee-test-key-1234567890'


def png():
    stream = io.BytesIO()
    Image.new('RGB', (3, 2), 'red').save(stream, 'PNG')
    return stream.getvalue()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('SITE_TOKEN', TOKEN)
    from app import create_app
    app = create_app({'TESTING': True, 'DATA_DIR': str(tmp_path / 'media'),
                      'FILEE_DATA_DIR': str(tmp_path / 'filee'),
                      'FILEE_RUNNER': str(tmp_path / 'absent-runner')})
    yield app
    manager = app.extensions.get('filee')
    if manager:
        manager.close()


def login(app):
    client = app.test_client()
    assert client.post('/login', json={'key': TOKEN}, headers=HEADERS).status_code == 200
    return client


def upload(client, content=None, filename='test.png', target='webp', headers=None):
    return client.post('/api/filee/jobs', data={'file': (io.BytesIO(png() if content is None else content), filename), 'target': target}, headers=HEADERS if headers is None else headers)


@pytest.fixture
def runner(app, tmp_path):
    path = tmp_path / 'fake-filee'
    import sys
    path.write_text('#!' + sys.executable + '\n' + '''# Deterministic test double, NOT Filee.
import sys
from pathlib import Path
from PIL import Image
root, command, source, flag, target, outflag, output, jsonflag = sys.argv[1:]
assert command == 'convert' and flag == '--to' and outflag == '-o' and jsonflag == '--json'
dest = Path(root) / output
dest.mkdir()
with Image.open(Path(root) / source) as image:
    image.save(dest / ('input.' + target), 'JPEG' if target == 'jpg' else target.upper())
''')
    path.chmod(0o700)
    app.config['FILEE_RUNNER'] = str(path)
    return path


def wait_job(client, ident):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        response = client.get('/api/filee/jobs/' + ident)
        assert response.status_code == 200, response.text
        if response.json['status'] in ('ready', 'error'):
            return response.json
        time.sleep(.02)
    pytest.fail('Fake runner did not complete')


def test_multipart_conversion_uses_owner_authenticated_download(app, runner):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, filename='../../untrusted.png')
    assert response.status_code == 202, response.text
    ident = response.json['id']
    record = wait_job(client, ident)
    assert record['status'] == 'ready', record
    assert set(record) == {'id', 'status', 'target', 'download_url'}
    result = client.get(record['download_url'])
    assert result.status_code == 200
    assert result.mimetype == 'image/webp'
    assert result.data[:4] == b'RIFF' and result.data[8:12] == b'WEBP'
    assert 'attachment' in result.headers['Content-Disposition']
    assert app.config['MAX_CONTENT_LENGTH'] == 4096
    workspace = Path(app.config['FILEE_DATA_DIR']) / ident
    assert (workspace / 'input.png').read_bytes() == png()
    assert not (workspace.parent / 'untrusted.png').exists()
    stranger = login(app)
    stranger.get('/dosya-donustur/')
    assert stranger.get('/api/filee/jobs/' + ident).status_code == 404
    assert stranger.get(record['download_url']).status_code == 404
    assert app.test_client().get(record['download_url']).status_code == 401


@pytest.mark.parametrize('filename,content,target', [
    ('test.svg', b'<svg/>', 'png'), ('test.png', b'<html>bad</html>', 'webp'),
    ('test.jpg', png(), 'webp'), ('test.png', png(), '--evil'),
    ('test.png', png(), 'mp3'), ('test.pdf', b'%PDF-1.7', 'png'),
    ('https://host/image', png(), 'webp'), ('test.mp4', b'not-mp4', 'mp3'),
    ('test.zip', b'PK\\x03\\x04', 'png'), ('test.png', b'', 'webp'),
    ('test.png\x00.png', png(), 'webp'),
])
def test_invalid_upload_never_runs(app, runner, filename, content, target):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, content, filename, target)
    assert response.status_code == 400, response.text
    assert set(response.json) == {'error'}
    assert not app.extensions['filee'].records


def corrupt_png_idat_crc(content):
    data = bytearray(content)
    offset = 8
    while offset < len(data):
        length = int.from_bytes(data[offset:offset + 4], 'big')
        if data[offset + 4:offset + 8] == b'IDAT':
            data[offset + 8 + length] ^= 1
            return bytes(data)
        offset += 12 + length
    raise AssertionError('PNG fixture has no IDAT chunk')


def test_invalid_idat_crc_upload_leaves_no_orphan_and_accepts_next_job(app, runner):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, corrupt_png_idat_crc(png()))
    assert response.status_code == 400, response.text
    assert set(response.json) == {'error'}
    manager = app.extensions['filee']
    assert not manager.records
    assert not list(manager.root.iterdir())
    response = upload(client)
    assert response.status_code == 202, response.text
    assert wait_job(client, response.json['id'])['status'] == 'ready'


def test_invalid_output_idat_crc_cleans_job_and_next_queued_job_completes(app, runner, monkeypatch):
    from threading import Event
    source = io.BytesIO()
    Image.new('RGB', (3, 2), 'red').save(source, 'JPEG')
    runner.write_text(runner.read_text() + '''
result = dest / ('input.' + target)
data = bytearray(result.read_bytes())
offset = 8
while offset < len(data):
    length = int.from_bytes(data[offset:offset + 4], 'big')
    if data[offset + 4:offset + 8] == b'IDAT':
        data[offset + 8 + length] ^= 1
        result.write_bytes(data)
        break
    offset += 12 + length
''')
    manager = app.extensions['filee']
    entered, release = Event(), Event()
    run = manager._run

    def blocked_run(ident):
        entered.set()
        assert release.wait(3), 'Test did not release worker'
        run(ident)

    monkeypatch.setattr(manager, '_run', blocked_run)
    client = login(app)
    client.get('/dosya-donustur/')
    first = upload(client, source.getvalue(), 'test.jpg', 'png')
    assert first.status_code == 202, first.text
    try:
        assert entered.wait(3)
        second = upload(client)  # WEBP has no IDAT chunk and remains valid.
        assert second.status_code == 202, second.text
        assert manager.records[second.json['id']]['status'] == 'queued'
    finally:
        release.set()
    assert wait_job(client, first.json['id'])['status'] == 'error'
    assert not (manager.root / first.json['id']).exists()
    assert wait_job(client, second.json['id'])['status'] == 'ready'
    assert manager.worker.is_alive()


@pytest.mark.parametrize('failure_point', ['validation', 'record'])
@pytest.mark.parametrize('exception_type', [RuntimeError, KeyboardInterrupt, SystemExit])
def test_unregistered_submission_failure_cleans_workspace_and_reraises(app, runner, monkeypatch, failure_point, exception_type):
    import filee_worker
    from werkzeug.datastructures import FileStorage
    manager = app.extensions['filee']
    failure = exception_type('submission interrupted')

    def fail(*args):
        raise failure

    with monkeypatch.context() as patch:
        if failure_point == 'validation':
            patch.setattr(filee_worker, 'validate_input', fail)
        else:
            patch.setattr(manager, 'clock', fail)
        with pytest.raises(exception_type) as caught:
            manager.submit('owner', FileStorage(stream=io.BytesIO(png()), filename='test.png'), 'webp')
        assert caught.value is failure
    assert not manager.records
    assert not list(manager.root.iterdir())
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client)
    assert response.status_code == 202, response.text
    assert wait_job(client, response.json['id'])['status'] == 'ready'


def test_same_format_is_rejected_before_job_is_queued(app, runner):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, filename='same.png', target='png')
    assert response.status_code == 400
    assert not app.extensions['filee'].records


def test_legitimate_filee_cache_nesting_is_allowed_and_bounded(app, runner):
    source = runner.read_text()
    source = source.replace("dest.mkdir()", "dest.mkdir()\ncache = Path(root) / 'cache/filee/buildhash/jobhash/step'\ncache.mkdir(parents=True)\n(cache / 'intermediate.tmp').write_bytes(b'bounded-work')")
    runner.write_text(source)
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    assert wait_job(client, ident)['status'] == 'ready'


def test_download_descriptor_offset_is_zero_for_gunicorn_sendfile(app, runner):
    import os
    import sys
    runner.write_text('#!' + sys.executable + '\n' + '''
import sys
from pathlib import Path
root = Path(sys.argv[1])
(root / 'output').mkdir()
(root / 'output/input.mp3').write_bytes(b'ID3' + bytes(125))
''')
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, content=bytes((0, 0, 0, 24)) + b'ftypisom' + bytes(20), filename='test.mp4', target='mp3')
    ident = response.json['id']
    record = wait_job(client, ident)
    assert record is not None and record['status'] == 'ready'
    with app.extensions['filee'].open_output(ident) as stream:
        assert stream.tell() == 0
        assert os.lseek(stream.fileno(), 0, os.SEEK_CUR) == 0
        assert stream.read().startswith(b'ID3')


def test_missing_runner_fails_closed_without_workspace(app):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client)
    assert response.status_code == 503
    assert not Path(app.config['FILEE_DATA_DIR']).exists()
    assert app.config['FILEE_RUNNER'] not in response.text


@pytest.mark.parametrize('size', [20 * 1024 * 1024 + 1, 21 * 1024 * 1024])
def test_upload_limits_are_scoped_and_turkish(app, runner, size):
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, png() + b'x' * size)
    assert response.status_code == 413
    assert response.is_json and 'error' in response.json
    assert not app.extensions['filee'].records
    assert not list(Path(app.config['FILEE_DATA_DIR']).glob('*'))
    assert client.post('/login', data=b'x' * 5000, content_type='application/json', headers=HEADERS).status_code == 413
    assert client.post('/login', data={'key': TOKEN}, headers=HEADERS).status_code == 403


def test_serial_queue_includes_retained_jobs_in_four_record_limit(app, runner):
    text = runner.read_text()
    runner.write_text(text.replace('import sys\n', 'import sys, time\ntime.sleep(.35)\n', 1))
    client = login(app)
    client.get('/dosya-donustur/')
    responses = [upload(client) for _ in range(4)]
    assert [r.status_code for r in responses] == [202] * 4
    ids = [r.json['id'] for r in responses]
    states = [client.get('/api/filee/jobs/' + ident).json['status'] for ident in ids]
    assert states.count('running') == 1 and states.count('queued') == 3
    assert upload(client).status_code == 429
    for ident in ids:
        assert wait_job(client, ident)['status'] == 'ready'
    assert upload(client).status_code == 429
    assert len(list(Path(app.config['FILEE_DATA_DIR']).iterdir())) == 4


def test_ttl_janitor_deletes_without_followup_request(app, runner):
    manager = app.extensions['filee']
    now = [10000.0]
    manager.clock = lambda: now[0]
    manager.janitor_interval = .02
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    assert wait_job(client, ident)['status'] == 'ready'
    now[0] += 3601
    end = time.monotonic() + 2
    while Path(app.config['FILEE_DATA_DIR'], ident).exists() and time.monotonic() < end:
        time.sleep(.02)
    assert not Path(app.config['FILEE_DATA_DIR'], ident).exists()
    assert client.get('/api/filee/jobs/' + ident).status_code == 404
    assert client.get('/api/filee/download/' + ident).status_code == 404
    assert ident not in manager.records


def test_timeout_kills_runner_process_group_and_leaks_no_details(app, runner):
    import os
    import sys
    pids = runner.with_suffix('.pids')
    runner.write_text('#!' + sys.executable + '\n' + f'''
import os, subprocess, time
child = subprocess.Popen(['/bin/sleep', '30'])
open({str(pids)!r}, 'w').write(str(os.getpid()) + ' ' + str(child.pid))
time.sleep(30)
''')
    manager = app.extensions['filee']
    manager.timeout = .25
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    record = wait_job(client, ident)
    assert record['status'] == 'error'
    assert str(runner) not in json.dumps(record)
    assert client.get('/api/filee/download/' + ident).status_code == 409
    for pid in pids.read_text().split():
        status = Path('/proc', pid, 'stat')
        assert not status.exists() or status.read_text().split()[2] == 'Z'
    assert not Path(manager.root, ident).exists()


@pytest.mark.parametrize('attack', ['bytes', 'entries'])
def test_live_workspace_growth_kills_before_timeout(app, runner, attack):
    import sys
    runner.write_text('#!' + sys.executable + '\n' + f'''
import sys, time
from pathlib import Path
root = Path(sys.argv[1])
if {attack!r} == 'bytes':
    (root / 'temporary').write_bytes(b'x' * 16384)
else:
    for i in range(10):
        (root / str(i)).write_text('x')
time.sleep(10)
''')
    manager = app.extensions['filee']
    manager.max_job_bytes = 8192
    manager.max_entries = 8
    manager.timeout = 4
    client = login(app)
    client.get('/dosya-donustur/')
    started = time.monotonic()
    record = wait_job(client, upload(client).json['id'])
    assert record['status'] == 'error'
    assert time.monotonic() - started < 1.5
    assert not list(manager.root.iterdir())


@pytest.mark.parametrize('attack', ['file_symlink', 'directory_symlink', 'hardlink', 'multiple', 'header', 'oversized', 'fifo', 'name'])
def test_untrusted_runner_outputs_never_become_downloads(app, runner, attack):
    actions = {
        'file_symlink': "result.unlink(); result.symlink_to(Path(root) / source)",
        'directory_symlink': "dest.rename(Path(root) / 'elsewhere'); dest.symlink_to(Path(root) / 'elsewhere', target_is_directory=True)",
        'hardlink': "result.unlink(); os.link(Path(root) / source, result)",
        'multiple': "(dest / 'second.webp').write_bytes(result.read_bytes())",
        'header': "result.write_bytes(b'<script>bad</script>')",
        'oversized': "result.write_bytes(result.read_bytes() + b'x' * 4096)",
        'fifo': "result.unlink(); os.mkfifo(result)",
        'name': "result.rename(dest / 'unknown.webp')",
    }
    runner.write_text(runner.read_text() + "\nimport os\nresult = dest / ('input.' + target)\n" + actions[attack] + '\n')
    manager = app.extensions['filee']
    manager.max_output_bytes = 2048
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    assert wait_job(client, ident)['status'] == 'error'
    assert client.get('/api/filee/download/' + ident).status_code == 409


@pytest.mark.parametrize('attack', ['symlink', 'header', 'directory_symlink'])
def test_download_revalidates_opened_file(app, runner, attack, tmp_path):
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    record = wait_job(client, ident)
    assert record['status'] == 'ready'
    output = Path(app.config['FILEE_DATA_DIR'], ident, 'output')
    result = output / 'input.webp'
    if attack == 'symlink':
        secret = tmp_path / 'secret'
        secret.write_text('must-not-leak')
        result.unlink()
        result.symlink_to(secret)
    elif attack == 'header':
        result.write_text('must-not-leak')
    else:
        output.rename(output.with_name('moved'))
        output.symlink_to(output.with_name('moved'), target_is_directory=True)
    response = client.get(record['download_url'])
    assert response.status_code == 410
    assert b'must-not-leak' not in response.data


@pytest.mark.parametrize('target', ['png', 'jpg', 'pdf'])
def test_allowed_image_outputs_are_validated(app, runner, target):
    client = login(app)
    client.get('/dosya-donustur/')
    source = io.BytesIO()
    Image.new('RGB', (3, 2), 'red').save(source, 'JPEG' if target == 'png' else 'PNG')
    response = upload(client, content=source.getvalue(), filename='test.jpg' if target == 'png' else 'test.png', target=target)
    record = wait_job(client, response.json['id'])
    assert record['status'] == 'ready'
    response = client.get(record['download_url'])
    assert response.status_code == 200
    assert response.mimetype == {'png': 'image/png', 'jpg': 'image/jpeg', 'pdf': 'application/pdf'}[target]


def test_mp4_mp3_contract_uses_runner_and_validates_audio_header(app, runner):
    import sys
    runner.write_text('#!' + sys.executable + '\n' + '''
import sys
from pathlib import Path
root, command, source, flag, target, outflag, output, jsonflag = sys.argv[1:]
assert (source, target) == ('input.mp4', 'mp3')
folder = Path(root) / output
folder.mkdir()
(folder / 'input.mp3').write_bytes(b'ID3' + bytes(32))
''')
    client = login(app)
    client.get('/dosya-donustur/')
    content = bytes.fromhex('000000206674797069736f6d') + bytes(32)
    record = wait_job(client, upload(client, content, 'movie.mp4', 'mp3').json['id'])
    assert record['status'] == 'ready'
    assert client.get(record['download_url']).mimetype == 'audio/mpeg'


def test_restart_cleans_only_uuid_orphans_without_following_links(tmp_path):
    import uuid
    from filee_worker import FileeJobs
    root = tmp_path / 'filee'
    root.mkdir(mode=0o700)
    outside = tmp_path / 'outside'
    outside.mkdir()
    secret = outside / 'keep'
    secret.write_text('private')
    orphan = root / str(uuid.uuid4())
    orphan.mkdir()
    (orphan / 'link').symlink_to(outside, target_is_directory=True)
    (root / str(uuid.uuid4())).symlink_to(outside, target_is_directory=True)
    manager = FileeJobs(root, lambda: '/missing')
    try:
        assert not list(root.iterdir())
        assert secret.read_text() == 'private'
    finally:
        manager.close()


@pytest.mark.parametrize('attack', ['symlink_root', 'unknown_entry', 'reservation'])
def test_workspace_admission_fails_closed(app, runner, tmp_path, attack):
    root = Path(app.config['FILEE_DATA_DIR'])
    if attack == 'symlink_root':
        outside = tmp_path / 'outside'
        outside.mkdir()
        root.symlink_to(outside, target_is_directory=True)
    elif attack == 'unknown_entry':
        root.mkdir(mode=0o700)
        (root / 'do-not-delete').write_text('keep')
    else:
        app.extensions['filee'].max_total_bytes = 1
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client)
    assert response.status_code in (429, 503)
    assert not app.extensions['filee'].records
    if attack == 'unknown_entry':
        assert (root / 'do-not-delete').read_text() == 'keep'
    if attack == 'symlink_root':
        assert not list(outside.iterdir())


def test_upload_parsing_has_independent_single_inflight_admission(app, runner):
    manager = app.extensions['filee']
    client = login(app)
    client.get('/dosya-donustur/')
    gate = getattr(manager, 'upload_gate', None)
    assert gate is not None, 'Multipart ayrıştırması da kapasiteyle sınırlandırılmalı.'
    assert gate.acquire(blocking=False)
    try:
        assert upload(client).status_code == 429
        assert not manager.records
    finally:
        gate.release()
    assert upload(client).status_code == 202


@pytest.mark.parametrize('attack', ['extra_flag', 'duplicate_target', 'duplicate_file', 'extra_file'])
def test_multipart_contract_rejects_extra_and_duplicate_fields(app, runner, attack):
    from werkzeug.datastructures import MultiDict
    data = MultiDict([('file', (io.BytesIO(png()), 'image.png')), ('target', 'webp')])
    data.add({'extra_flag':'replace', 'duplicate_target':'target', 'duplicate_file':'file', 'extra_file':'other'}[attack],
             (io.BytesIO(png()), 'second.png') if attack in ('duplicate_file', 'extra_file') else 'png')
    client = login(app)
    client.get('/dosya-donustur/')
    response = client.post('/api/filee/jobs', data=data, headers=HEADERS)
    assert response.status_code == 400
    assert not app.extensions['filee'].records


def test_runner_may_not_replace_source_upload(app, runner):
    runner.write_text(runner.read_text() + "\n(Path(root) / source).write_bytes(b'changed')\n")
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    assert wait_job(client, ident)['status'] == 'error'


def test_storage_io_errors_are_generic_and_close_admission(app, runner, monkeypatch):
    manager = app.extensions['filee']
    def unavailable():
        raise OSError('/private/operator/path must never leak')
    monkeypatch.setattr(manager, '_verify_root', unavailable)
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client)
    assert response.status_code == 503
    assert response.is_json and '/private' not in response.text
    assert not manager.records


def test_disk_headroom_is_reserved_before_upload_copy(app, runner, monkeypatch):
    import filee_worker
    from collections import namedtuple
    usage = namedtuple('usage', 'total used free')(100, 100, 0)
    monkeypatch.setattr(filee_worker.shutil, 'disk_usage', lambda path: usage)
    client = login(app)
    client.get('/dosya-donustur/')
    assert upload(client).status_code == 429
    assert not app.extensions['filee'].records


def test_workspace_scan_does_not_follow_directory_swap(app, tmp_path, monkeypatch):
    import os
    manager = app.extensions['filee']
    manager.root.mkdir(mode=0o700)
    job = manager.root / '11111111-1111-4111-8111-111111111111'
    job.mkdir()
    nested = job / 'nested'
    nested.mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'private').write_bytes(b'x' * 65536)
    real_scandir = os.scandir
    class Entry:
        def __init__(self, entry):
            self.entry = entry
            self.name, self.path = entry.name, entry.path
        def stat(self, **kwargs):
            result = self.entry.stat(**kwargs)
            if self.name == 'nested' and not nested.is_symlink():
                nested.rmdir()
                nested.symlink_to(outside, target_is_directory=True)
            return result
    from contextlib import contextmanager
    @contextmanager
    def swapped_scandir(folder):
        with real_scandir(folder) as entries:
            yield (Entry(entry) for entry in entries)
    monkeypatch.setattr(os, 'scandir', swapped_scandir)
    try:
        measured = manager._measure(job)
    except (OSError, ValueError):
        pass  # A raced directory is rejected, rather than followed.
    else:
        assert measured == 0, 'Dizin değişimi sunucudaki dosyalara yönelmemeli.'


def test_ttl_cleanup_never_follows_replaced_root(app, runner, tmp_path):
    manager = app.extensions['filee']
    now = [10000.0]
    manager.clock = lambda: now[0]
    client = login(app)
    client.get('/dosya-donustur/')
    ident = upload(client).json['id']
    assert wait_job(client, ident)['status'] == 'ready'
    manager.root.rename(manager.root.with_name('saved-root'))
    outside = tmp_path / 'outside'
    (outside / ident).mkdir(parents=True)
    keep = outside / ident / 'keep'
    keep.write_text('never delete')
    manager.root.symlink_to(outside, target_is_directory=True)
    now[0] += 3601
    manager.cleanup()
    assert keep.read_text() == 'never delete'
    assert client.get('/api/filee/jobs/' + ident).status_code == 404
    assert upload(client).status_code == 503


@pytest.mark.parametrize('size', [512 * 1024, 20 * 1024 * 1024])
def test_valid_large_upload_overrides_only_this_routes_limit(app, runner, size):
    client = login(app)
    client.get('/dosya-donustur/')
    content = png()
    content += b'x' * (size - len(content))
    response = upload(client, content)
    assert response.status_code == 202, response.text
    assert wait_job(client, response.json['id'])['status'] == 'ready'
    assert app.config['MAX_CONTENT_LENGTH'] == 4096


@pytest.mark.parametrize('change', [
    {'X-AgentHAL': None}, {'Origin': None}, {'Origin': 'https://evil.test'},
    {'Origin': 'http://localhost/'}, {'Origin': 'http://localhost:80'}, {'Sec-Fetch-Site': 'cross-site'},
])
def test_upload_keeps_exact_origin_and_fetch_metadata_checks(app, runner, change):
    client = login(app)
    client.get('/dosya-donustur/')
    headers = {**HEADERS, **change}
    headers = {key: value for key, value in headers.items() if value is not None}
    assert upload(client, headers=headers).status_code == 403
    assert not app.extensions['filee'].records


def test_upload_needs_main_auth_and_independent_owner_cookie(app, runner):
    assert upload(app.test_client()).status_code == 401
    client = login(app)
    assert upload(client).status_code == 403
    client.set_cookie('agenthal_filee_owner', 'invalid')
    assert upload(client).status_code == 403
    assert client.get('/api/filee/jobs/11111111-1111-4111-8111-111111111111').status_code == 404
    assert client.get('/api/filee/download/11111111-1111-4111-8111-111111111111').status_code == 404
    for endpoint in ('/login', '/api/jobs', '/api/sitewrap/export'):
        assert client.post(endpoint, data={'file': (io.BytesIO(png()), 'x.png')}, headers=HEADERS).status_code == 403


def test_pixel_and_animation_limits_reject_before_execution(app, runner, monkeypatch):
    import filee_worker
    monkeypatch.setattr(filee_worker, 'MAX_PIXELS', 5)
    client = login(app)
    client.get('/dosya-donustur/')
    assert upload(client).status_code == 400
    monkeypatch.setattr(filee_worker, 'MAX_PIXELS', 16_000_000)
    animation = io.BytesIO()
    Image.new('RGB', (2, 2), 'red').save(animation, 'PNG', save_all=True,
        append_images=[Image.new('RGB', (2, 2), 'blue')], duration=100, loop=0)
    assert upload(client, animation.getvalue()).status_code == 400
    assert not app.extensions['filee'].records


@pytest.mark.parametrize('extension,format_name', [('JpEg', 'JPEG'), ('webp', 'WEBP')])
def test_image_magic_matches_case_insensitive_allowlisted_extension(app, runner, extension, format_name):
    content = io.BytesIO()
    Image.new('RGB', (2, 2), 'red').save(content, format_name)
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, content.getvalue(), 'upload.' + extension, 'png')
    assert response.status_code == 202
    assert wait_job(client, response.json['id'])['status'] == 'ready'


def test_extreme_decompression_bomb_is_generic_invalid_input(app, runner):
    import struct
    import zlib
    data = bytearray(png())
    data[16:24] = struct.pack('>II', 100000, 100000)
    data[29:33] = struct.pack('>I', zlib.crc32(data[12:29]))
    client = login(app)
    client.get('/dosya-donustur/')
    response = upload(client, bytes(data))
    assert response.status_code == 400
    assert response.is_json and 'error' in response.json
    assert not app.extensions['filee'].records


def test_page_requires_auth_and_provisions_independent_owner_cookie(app):
    anon = app.test_client()
    response = anon.get('/dosya-donustur/')
    assert response.status_code == 200
    assert b'id="login-form"' in response.data and b'data-next="/dosya-donustur/"' in response.data
    assert b'id="filee-form"' not in response.data
    assert anon.get_cookie('agenthal_filee_owner') is None
    client = login(app)
    response = client.get('/dosya-donustur/')
    assert response.status_code == 200
    cookie = client.get_cookie('agenthal_filee_owner')
    assert cookie and len(cookie.value) == 64
    assert 'HttpOnly' in response.headers['Set-Cookie'] and 'SameSite=Strict' in response.headers['Set-Cookie']
    assert b'/static/themes.js' in response.data and b'/static/filee.js' in response.data
    assert 'sunucuya' in response.text and '1 saat' in response.text
    assert 'dosya-donustur' in login(app).get('/').text
    other = login(app)
    other.get('/dosya-donustur/')
    assert other.get_cookie('agenthal_filee_owner').value != cookie.value
