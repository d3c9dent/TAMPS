"""POSIX tool isolation for private builds and mathematical subprocesses."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

_MAX_OUTPUT = 2 * 1024 * 1024
# Runs before the OS sandbox starts. No user source or environment is evaluated.
_LIMIT_EXEC = """
import os, resource, sys
for kind, cap in [(resource.RLIMIT_CORE,0), (resource.RLIMIT_NOFILE,128),
                  (resource.RLIMIT_FSIZE,64<<20), (resource.RLIMIT_CPU,90)]:
    old=resource.getrlimit(kind)[1]
    cap=cap if old==resource.RLIM_INFINITY else min(old,cap)
    resource.setrlimit(kind,(cap,cap))
if sys.platform.startswith('linux'):
    resource.setrlimit(resource.RLIMIT_AS,(2<<30,2<<30))
    old=resource.getrlimit(resource.RLIMIT_NPROC)[1]
    limit=min(128,old) if old!=resource.RLIM_INFINITY else 128
    resource.setrlimit(resource.RLIMIT_NPROC,(limit,limit))
os.execv(sys.argv[1],sys.argv[1:])
"""


def regular_bytes(path: Path, limit: int) -> bytes:
    """Never follow the last link in a path returned by an untrusted program."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(f"Expected a bounded regular file: {path.name}")
        data = handle.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f"File size exceeded: {path.name}")
        return data


def _runtime_roots(executable: Path) -> list[Path]:
    # Mount known tool installations, never a home directory or a project root.
    roots = [Path(s) for s in (
        '/usr/bin', '/usr/sbin', '/usr/lib', '/usr/lib64', '/usr/libexec', '/usr/share',
        '/bin', '/lib', '/lib64', '/System', '/Library/TeX', '/Library/Fonts',
        '/Library/Developer/CommandLineTools', '/Library/Developer/DeveloperDiskImages',
        '/usr/local/texlive', '/etc/fonts', '/etc/texmf', '/var/lib/texmf',
        '/var/cache/fontconfig', '/usr/local/share/texmf', '/opt/homebrew/Cellar',
        '/opt/homebrew/opt', '/opt/homebrew/lib', '/opt/homebrew/share',
        '/Applications/Mathematica.app/Contents', '/Applications/Wolfram.app/Contents',
    ) if Path(s).exists()]
    prefix = Path(sys.base_prefix).resolve()
    # Only the interpreter and library subtrees of a base Python installation.
    if prefix not in {Path('/'), Path.home()}:
        roots.extend(path for path in (prefix / 'lib', prefix / 'bin') if path.is_dir())
    env = Path(sys.prefix)
    if env != prefix:
        roots.extend(p for p in (env / 'lib', env / 'bin', env / 'pyvenv.cfg') if p.exists())
    roots.append(executable.resolve())
    return list(dict.fromkeys(roots))


def _command(argv: list[str], work: Path) -> list[str]:
    executable = Path(argv[0])
    roots = _runtime_roots(executable)
    if sys.platform == 'darwin':
        sandbox = shutil.which('sandbox-exec')
        if not sandbox:
            raise RuntimeError('The macOS sandbox-exec isolation tool is unavailable.')
        quoted = json.dumps
        reads = ' '.join(f'(subpath {quoted(str(root.resolve()))})' for root in roots)
        children = ''
        if executable.name == 'biber':
            # TeX Live packages Biber as a PAR archive. Its trusted launcher
            # forks developer tools and a Perl helper extracted inside the build.
            helpers = ('/bin/sh', '/bin/bash', '/usr/bin/xcode-select', '/usr/bin/xcrun',
                       '/usr/bin/lipo', '/Library/Developer/CommandLineTools/usr/bin/lipo',
                       str((executable.parent / 'kpsewhich').resolve()))
            children = ('(allow process-fork)(allow process-exec '
                        + ' '.join(f'(literal {quoted(h)})' for h in helpers)
                        + f' (subpath {quoted(str(work))}))(allow file-read* '
                          '(literal "/private/var/db/xcode_select_link"))')
        profile = (
            '(version 1)(deny default)(import "system.sb")'
            '(deny network*)(deny mach-lookup)(allow sysctl-read)'
            '(allow file-read-metadata)'
            f'(allow file-read* file-map-executable {reads} (subpath {quoted(str(work))}))'
            f'(allow file-write* (subpath {quoted(str(work))}))'
            f'(allow process-exec (literal {quoted(str(executable.resolve()))}))' + children
        )
        return [sandbox, '-p', profile, *argv]
    if sys.platform.startswith('linux'):
        sandbox = shutil.which('bwrap')
        if not sandbox:
            raise RuntimeError('Linux builds and computations require bubblewrap (bwrap).')
        # Rebuild the filesystem view from an empty root. No home, network, host
        # /tmp, pid namespace, service sockets, credentials or repository mount.
        args = [sandbox, '--die-with-parent', '--unshare-all', '--cap-drop', 'ALL',
                '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp']
        # bwrap requires a writable parent mount while constructing child mounts.
        # Retain distro symlinks (/bin, /lib64) and avoid binding twice under /usr.
        mounted: list[Path] = []
        for root in sorted(set(roots), key=lambda p: (len(p.parts), str(p))):
            if any(parent in mounted for parent in root.parents):
                continue
            if root.is_symlink():
                args += ['--symlink', os.readlink(root), str(root)]
            else:
                args += ['--ro-bind', str(root), str(root)]
            mounted.append(root)
        return [*args, '--bind', str(work), str(work), '--chdir', str(work), '--', *argv]
    raise RuntimeError('This tool requires Linux bubblewrap or the macOS sandbox.')


def execute(argv: list[str], cwd: Path, timeout: float = 60, extra_env: dict | None = None) -> dict:
    start = time.monotonic()
    result: dict = {'argv': [Path(argv[0]).name, *argv[1:]], 'ok': False,
              'stdout': '', 'stderr': '', 'exit_code': None, 'elapsed_s': 0.0, 'runtime_error': False}
    try:
        work = cwd.resolve(strict=True)
        command = _command(argv, work)
        # External command names and environment are host-selected. Untrusted
        # code sees only these variables, even when an API key exists in the parent.
        env = {'HOME': str(work), 'TMPDIR': str(work), 'PATH': f'{Path(argv[0]).parent}:/usr/bin:/bin',
               'LANG': 'C', 'LC_ALL': 'C', 'TZ': 'UTC', 'OPENBLAS_NUM_THREADS': '1',
               'OMP_NUM_THREADS': '1', **(extra_env or {})}
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            process = subprocess.Popen([sys.executable, '-I', '-S', '-c', _LIMIT_EXEC, *command],
                                       cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=stdout,
                                       stderr=stderr, start_new_session=True)
            try:
                process.wait(timeout)
            except subprocess.TimeoutExpired:
                result['runtime_error'] = True
                result['stderr'] = 'Tool execution timed out. '
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
            result['exit_code'] = process.returncode
            result['ok'] = process.returncode == 0 and not result['stderr']
            for stream, name in [(stdout, 'stdout'), (stderr, 'stderr')]:
                stream.seek(0)
                data = stream.read(_MAX_OUTPUT + 1)
                if len(data) > _MAX_OUTPUT:
                    result['ok'] = False
                    data = data[:_MAX_OUTPUT] + b'\nTool output limit exceeded.'
                result[name] += data.decode('utf-8', errors='replace')
            if result['stderr'].lstrip().startswith(('sandbox-exec:', 'bwrap:', 'dyld[')):
                result['runtime_error'] = True
    except (OSError, ValueError, RuntimeError) as exc:
        result['stderr'] = str(exc)
        result['runtime_error'] = True
    result['elapsed_s'] = round(time.monotonic() - start, 4)
    return result
