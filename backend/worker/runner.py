import logging
import multiprocessing
import os
from multiprocessing.connection import Connection
from typing import Callable

from backend.bootstrap.config import RQ_CHILD_CLEANUP_WAIT


LOGGER = logging.getLogger(__name__)


class ChildFailed(RuntimeError):
    pass


class ChildTimedOut(ChildFailed):
    pass


def _run_target(
    result: Connection, target: Callable[..., None], job_id: str, args: tuple
) -> None:
    with result:
        try:
            target(job_id, *args)
        except Exception as error:
            LOGGER.error("Job %s child failed (%s)", job_id, type(error).__name__)
            result.send_bytes(b"0")
            raise SystemExit(1) from None
        result.send_bytes(b"1")


def run_child(
    target: Callable[..., None], job_id: str, args: tuple, *, timeout: float
) -> int:
    """Run one spawn child and return its PID on success."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    with receiver, sender:
        process = context.Process(
            target=_run_target, args=(sender, target, job_id, args)
        )
        try:
            process.start()
            sender.close()
            pid = process.pid
            assert pid is not None
            LOGGER.info(
                "Started job %s dispatcher_pid=%d child_pid=%d",
                job_id,
                os.getpid(),
                pid,
            )
            process.join(timeout)
            if process.exitcode is None:
                raise ChildTimedOut("Background job exceeded its child deadline.")
            outcome = None
            try:
                if receiver.poll():
                    outcome = receiver.recv_bytes(maxlength=1)
            except (EOFError, OSError):
                pass
            if outcome == b"0":
                raise ChildFailed("Background job child reported failure.")
            if process.exitcode != 0:
                raise ChildFailed(
                    f"Background job child exited with code {process.exitcode}."
                )
            if outcome == b"1":
                return pid
            raise ChildFailed("Background job child did not confirm success.")
        finally:
            if process.pid is not None and process.is_alive():
                process.terminate()
                process.join(RQ_CHILD_CLEANUP_WAIT)
                if process.is_alive():
                    process.kill()
                    process.join(RQ_CHILD_CLEANUP_WAIT)
            if process.pid is not None:
                if process.exitcode is None:
                    LOGGER.error(
                        "Could not reap job %s child_pid=%d", job_id, process.pid
                    )
                    raise ChildFailed("Background job child could not be reaped.")
                LOGGER.info(
                    "Reaped job %s child_pid=%d exit_code=%d",
                    job_id,
                    process.pid,
                    process.exitcode,
                )
            process.close()
