"""Distinguish a restricted test host from a failed program inside the sandbox."""
import pytest


def require_sandbox(receipt):
    host_errors = (
        'sandbox_apply: Operation not permitted',
        'Linux builds and computations require bubblewrap (bwrap).',
        'bwrap: Creating new namespace failed:',
        'bwrap: No permissions to create new namespace',
    )
    if receipt['runtime_error'] and any(reason in receipt['error'] for reason in host_errors):
        pytest.skip('Host sandbox unavailable: ' + receipt['error'])
