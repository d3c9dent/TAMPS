"""Isolated mathematical tool executions and independently replayable receipts."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from .isolation import execute


@dataclass(frozen=True)
class Adapter:
    """A trusted install-time tool definition. Agent input cannot supply argv."""
    executable: str
    suffix: str
    args: tuple[str, ...] = ()


ADAPTERS = {
    'python': Adapter(sys.executable, '.py', ('-I', '-S')),
    'sympy': Adapter(sys.executable, '.py', ('-I',)),
    'sage': Adapter('sage', '.sage'),
    'mathematica': Adapter('wolframscript', '.wls', ('-file',)),
    'lean': Adapter('lean', '.lean'),
}


def available_tools() -> dict[str, bool]:
    from importlib.util import find_spec
    status = {name: bool(shutil.which(tool.executable)) for name, tool in ADAPTERS.items()}
    status['sympy'] = status['sympy'] and find_spec('sympy') is not None
    return status


def run_calculation(spec: dict, out: Path, *, allow_mathematica: bool = False,
                    adapters: dict[str, Adapter] | None = None) -> dict:
    """Execute one code specimen in a fresh sandbox, retain input, outputs and provenance."""
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = {'ok': False, 'adapter': spec.get('adapter'), 'result': '', 'error': '',
              'scope': 'tool execution only', 'runtime_error': False}
    try:
        name, code = spec['adapter'], spec['code']
        adapter = (adapters if adapters is not None else ADAPTERS)[name]
        if name == 'mathematica' and not allow_mathematica:
            raise RuntimeError('Mathematica execution requires operator authorization.')
        if not isinstance(code, str) or not code.strip() or len(code.encode()) > 96 * 1024:
            raise ValueError('Expected a nonempty calculation of at most 96 KiB.')
        binary = shutil.which(adapter.executable)
        if not binary:
            raise RuntimeError(f'The {name} executable is unavailable.')
        with tempfile.TemporaryDirectory(prefix='tamps-calc-') as temporary:
            directory = Path(temporary)
            script = 'calculation' + adapter.suffix
            (directory / script).write_text(code, encoding='utf-8')
            (out / script).write_text(code, encoding='utf-8')
            execution = execute([binary, *adapter.args, script], directory)
        result.update(ok=execution['ok'], result=execution['stdout'].replace('\r\n', '\n').rstrip(),
                      error=execution['stderr'], runtime_error=execution['runtime_error'], execution=execution,
                      code_sha256=hashlib.sha256(code.encode()).hexdigest())
        if not result['ok'] and not result['error']:
            result['error'] = f"Process exited with status {execution['exit_code']}."
    except (KeyError, ValueError, TypeError, OSError, RuntimeError) as exc:
        result['runtime_error'] = isinstance(exc, (OSError, RuntimeError))
        result['error'] = str(exc)
    fd, tmp = tempfile.mkstemp(dir=out)
    with os.fdopen(fd, 'w', encoding='utf-8') as receipt:
        json.dump(result, receipt, indent=2)
    os.replace(tmp, out / 'receipt.json')
    return result
