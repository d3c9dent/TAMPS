"""Supervise a sandboxed tool until completion or loss of its director's pipe."""
from __future__ import annotations

import os
import resource
import select
import signal
import subprocess
import sys


def limits() -> None:
    bounds = [(resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 128),
              (resource.RLIMIT_FSIZE, 64 << 20), (resource.RLIMIT_CPU, 90)]
    if sys.platform.startswith("linux"):
        bounds += [(resource.RLIMIT_AS, 2 << 30), (resource.RLIMIT_NPROC, 128)]
    for kind, cap in bounds:
        hard = resource.getrlimit(kind)[1]
        bounded = cap if hard == resource.RLIM_INFINITY else min(hard, cap)
        resource.setrlimit(kind, (bounded, bounded))


def main(argv: list[str]) -> int:
    # This standalone, single-threaded process owns and reaps the tool. Its stdin
    # is a private liveness pipe; only the director keeps the writing end open.
    child_changed = False

    def child_signal(signum, frame):
        nonlocal child_changed
        child_changed = True

    # Leave the one child waitable until group cleanup, so its PID stays reserved.
    signal.signal(signal.SIGCHLD, child_signal)
    tool = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True, preexec_fn=limits)
    try:
        while not child_changed:
            if select.select([sys.stdin.fileno()], [], [], 0.025)[0]:
                # EOF means timeout, director cancellation, or director process death.
                break
    finally:
        try:
            os.killpg(tool.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin can return EPERM for a group containing only an exited,
            # unreaped child. A missing parent must still terminate a live tool.
            if not child_changed:
                raise
        tool.wait()
    return tool.returncode if tool.returncode >= 0 else 128 - tool.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
