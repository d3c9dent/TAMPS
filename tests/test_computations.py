from __future__ import annotations

import json
import sys

import pytest

from tamps.computations import Adapter, run_calculation


def checked(spec, out, **kwargs):
    receipt = run_calculation(spec, out, **kwargs)
    if receipt['runtime_error'] and ('sandbox_apply: Operation not permitted' in receipt['error'] or
                                     'bwrap' in receipt['error']):
        pytest.skip('Requires permission to start the OS sandbox.')
    return receipt


def test_reproducible_real_execution(tmp_path):
    spec = {'adapter': 'python', 'code': 'print(sum(range(11)))'}
    first = checked(spec, tmp_path / 'first')
    second = checked(spec, tmp_path / 'second')
    assert first['ok'] and second['ok'], first['error']
    assert first['result'] == second['result'] == '55'
    assert json.loads((tmp_path / 'first/receipt.json').read_text()) == first
    assert first['code_sha256'] == second['code_sha256']


def test_python_cannot_read_parent_data_or_secrets(tmp_path, monkeypatch):
    private = tmp_path / 'unrelated.tex'
    private.write_text('private unpublished fixture')
    monkeypatch.setenv('TAMPS_TEST_PRIVATE_VARIABLE', 'not transmitted')
    spec = {'adapter': 'python', 'code': (
        "import os\nfrom pathlib import Path\n"
        "assert 'TAMPS_TEST_PRIVATE_VARIABLE' not in os.environ\n"
        f"try:\n    Path({str(private)!r}).read_bytes()\n"
        "except OSError:\n    print('isolated')\nelse:\n    raise ValueError('read escaped')\n")}
    result = checked(spec, tmp_path / 'receipt')
    assert result['ok'] and result['result'] == 'isolated', result['error']


def test_no_host_write(tmp_path):
    target = tmp_path / 'private'
    code = f"from pathlib import Path\nPath({str(target)!r}).write_text('x')"
    result = checked({'adapter': 'python', 'code': code}, tmp_path / 'run')
    assert not result['ok'] and not target.exists()


def test_unsupported_and_disabled_adapters(tmp_path):
    for adapter in ('invented-tool', 'mathematica'):
        result = run_calculation({'adapter': adapter, 'code': 'unused'}, tmp_path / adapter)
        assert not result['ok'] and result['error']


def test_custom_adapter_receipt(tmp_path):
    opts = {'adapters': {'custom': Adapter(sys.executable, '.py', ('-I', '-S'))}}
    result = checked({'adapter': 'custom', 'code': 'print(3**4)'}, tmp_path / 'record', **opts)
    assert result['ok'] and result['result'] == '81', result['error']
