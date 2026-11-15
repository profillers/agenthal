#!/usr/bin/python3
"""Root-owned, unprivileged Filee launcher; never accepts arbitrary CLI flags."""
import os
from pathlib import Path
import stat
import sys
from uuid import UUID

ROOT = Path('/var/lib/agenthal/filee')
APP = Path('/opt/agenthal/filee-tools/v2.4.1/Filee-2.4.1-linux-x64')
PAIRS = {
    'png': {'jpg', 'webp', 'pdf'},
    'jpg': {'png', 'webp', 'pdf'},
    'jpeg': {'png', 'jpg', 'webp', 'pdf'},
    'webp': {'png', 'jpg', 'pdf'},
    'pdf': {'png', 'jpg'},
    'mp4': {'mp3'},
    'wav': {'mp3'},
    'mp3': {'wav'},
}

def main():
    try:
        args = sys.argv[1:]
        if len(args) != 8:
            raise ValueError()
        directory, command, source, to_flag, target, output_flag, output, json_flag = args
        path = Path(directory)
        if (not path.is_absolute() or path.is_symlink() or not path.is_dir()
                or path.parent.resolve() != ROOT.resolve()
                or str(UUID(path.name, version=4)) != path.name
                or path.stat().st_uid != os.getuid()
                or (command, to_flag, output_flag, output, json_flag) != ('convert', '--to', '-o', 'output', '--json')):
            raise ValueError()
        ext = source.removeprefix('input.')
        if source != 'input.' + ext or ext not in PAIRS or target not in PAIRS[ext]:
            raise ValueError()
        src = path / source
        info = src.lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 20 * 1024 * 1024:
            raise ValueError()
        dest = path / 'output'
        if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
            raise ValueError()
        dest.mkdir(mode=0o700, exist_ok=True)
        if not (APP / 'filee-cli').is_file():
            raise ValueError()
    except (OSError, ValueError):
        print('Filee sandbox: invalid or unavailable request.', file=sys.stderr)
        return 64

    sandbox = [
        '/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session',
        '--cap-drop', 'ALL', '--clearenv',
        '--ro-bind', str(APP), '/app',
        '--ro-bind', '/usr/bin', '/usr/bin',
        '--ro-bind', '/usr/lib', '/usr/lib',
        '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
        '--dir', '/usr/share', '--dir', '/etc',
        '--proc', '/proc', '--dev', '/dev',
        '--bind', str(path.resolve()), '/work',
        '--tmpfs', '/tmp', '--chdir', '/work',
    ]
    if Path('/usr/lib64').exists():
        sandbox += ['--ro-bind', '/usr/lib64', '/usr/lib64', '--symlink', 'usr/lib64', '/lib64']
    for host in ['/usr/share/fonts', '/usr/share/fontconfig', '/etc/fonts', '/etc/ld.so.cache']:
        if Path(host).exists():
            sandbox += ['--ro-bind', host, host]
    env = {
        'PATH': '/app:/usr/bin', 'HOME': '/work/state',
        'FILEE_DATA_DIR': '/work/state', 'XDG_CACHE_HOME': '/work/cache',
        'TMPDIR': '/work/tmp', 'DOTNET_EnableDiagnostics': '0',
        'DOTNET_GCHeapHardLimit': '0x10000000', 'DOTNET_GCConserveMemory': '9',
        'MAGICK_MEMORY_LIMIT': '128MiB', 'MAGICK_MAP_LIMIT': '128MiB',
        'MAGICK_DISK_LIMIT': '64MiB', 'MAGICK_THREAD_LIMIT': '1',
        'MAGICK_TIME_LIMIT': '60', 'LANG': 'C.UTF-8',
    }
    for name in ['state', 'cache', 'tmp']:
        (path / name).mkdir(mode=0o700, exist_ok=True)
    for name, value in env.items():
        sandbox += ['--setenv', name, value]
    sandbox += ['/app/filee-cli'] + args[1:]
    argv = ['/usr/bin/prlimit', '--cpu=75', '--fsize=52428800', '--nofile=768', '--nproc=64', '--'] + sandbox
    os.execve(argv[0], argv, {'PATH': '/usr/bin:/bin'})

if __name__ == '__main__':
    raise SystemExit(main())
