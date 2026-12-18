"""Keep spawn targets independent of pytest, RQ and test-module imports.

Spawn imports the target's module before calling it. Loading test libraries
there can consume the short deadline before the signal handler is installed.
"""

import os
import signal
import time


def _record_pid(_job_id, filename):
    with open(filename, "w") as output:
        output.write(str(os.getpid()))


def _ignore_terminate(_job_id, filename):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _record_pid(_job_id, filename)
    time.sleep(30)


def _exit_without_result(_job_id, code):
    os._exit(code)


def _raise_in_child(_job_id):
    raise ValueError("Private exception details")
