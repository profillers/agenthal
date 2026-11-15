"""Launcher contract tests; exec is captured, real-engine checks are separate."""
import importlib.util
import os
from pathlib import Path
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('filee_launcher_test', ROOT / 'deployment/filee/sandbox_runner.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    work = tmp_path / 'work'
    work.mkdir()
    app = tmp_path / 'runtime'
    app.mkdir()
    (app / 'filee-cli').write_bytes(b'unit-test-placeholder-not-executed')
    monkeypatch.setattr(module, 'ROOT', work)
    monkeypatch.setattr(module, 'APP', app)
    job = work / str(uuid.uuid4())
    job.mkdir(mode=0o700)
    (job / 'input.png').write_bytes(b'validated-by-web-layer')
    return module, job


def argv(job):
    return ['runner', str(job), 'convert', 'input.png', '--to', 'webp', '-o', 'output', '--json']


@pytest.mark.parametrize('attack', ['outside', 'invalid_uuid', 'extra_flag', 'source_path', 'bad_format', 'source_symlink', 'output_symlink'])
def test_launcher_rejects_invalid_request_without_execution(sandbox, monkeypatch, tmp_path, attack):
    module, job = sandbox
    args = argv(job)
    if attack == 'outside':
        args[1] = str(tmp_path)
    elif attack == 'invalid_uuid':
        other = job.with_name('not-a-uuid')
        job.rename(other)
        args[1] = str(other)
    elif attack == 'extra_flag':
        args.append('--watch')
    elif attack == 'source_path':
        args[3] = '../input.png'
    elif attack == 'bad_format':
        args[5] = 'html'
    elif attack == 'source_symlink':
        (job / 'input.png').unlink()
        (job / 'input.png').symlink_to(tmp_path / 'outside')
    elif attack == 'output_symlink':
        (job / 'output').symlink_to(tmp_path, target_is_directory=True)
    monkeypatch.setattr(sys, 'argv', args)
    def unexpected(*_):
        pytest.fail('Rejected request must never reach exec')
    monkeypatch.setattr(os, 'execve', unexpected)
    assert module.main() == 64


def test_launcher_constructs_job_only_networkless_sandbox_and_clears_environment(sandbox, monkeypatch):
    module, job = sandbox
    monkeypatch.setattr(sys, 'argv', argv(job))
    monkeypatch.setenv('SITE_TOKEN', 'synthetic-must-not-inherit')
    captured = {}
    class Captured(Exception):
        pass
    def execute(path, args, env):
        captured.update(path=path, args=args, env=env)
        raise Captured()
    monkeypatch.setattr(os, 'execve', execute)
    with pytest.raises(Captured):
        module.main()
    args = captured['args']
    assert captured['path'] == '/usr/bin/prlimit'
    assert '--cpu=75' in args and '--fsize=52428800' in args and '--nofile=768' in args
    for flag in ['--unshare-all', '--die-with-parent', '--new-session', '--clearenv']:
        assert flag in args
    assert args[args.index('--cap-drop') + 1] == 'ALL'
    writable = [args[i + 1:i + 3] for i, value in enumerate(args) if value == '--bind']
    assert writable == [[str(job.resolve()), '/work']]
    assert args[args.index('--ro-bind') + 1:args.index('--ro-bind') + 3] == [str(module.APP), '/app']
    assert 'SITE_TOKEN' not in captured['env'] and 'synthetic-must-not-inherit' not in args
    assert args[-8:] == ['/app/filee-cli', 'convert', 'input.png', '--to', 'webp', '-o', 'output', '--json']
