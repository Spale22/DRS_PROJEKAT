import os
import signal
import subprocess
import sys
import time
from typing import Dict

from backend.bootstrap.demo_config import demo_enabled
from backend.bootstrap.config import (
    ENGINE_FINAL_WAIT_TIMEOUT,
    ENGINE_POLL_INTERVAL,
    ENGINE_SHUTDOWN_TIMEOUT,
    GUNICORN_GRACEFUL_TIMEOUT,
    engine_port,
    gunicorn_threads,
)


def signal_group(pid: int, signum: int) -> bool:
    try:
        os.killpg(pid, signum)
    except ProcessLookupError:
        return False
    return True


def stop_processes(processes: Dict[str, subprocess.Popen], signum: int) -> None:
    active_groups = {
        process.pid
        for process in processes.values()
        if signal_group(process.pid, signum)
    }
    deadline = time.monotonic() + ENGINE_SHUTDOWN_TIMEOUT
    while active_groups and time.monotonic() < deadline:
        for process in processes.values():
            process.poll()
        active_groups = {pid for pid in active_groups if signal_group(pid, 0)}
        if active_groups:
            time.sleep(ENGINE_POLL_INTERVAL)

    for pid in active_groups:
        print(
            f"Process group {pid} exceeded shutdown deadline. Sending SIGKILL.",
            file=sys.stderr,
        )
        signal_group(pid, signal.SIGKILL)
    for process in processes.values():
        process.wait(timeout=ENGINE_FINAL_WAIT_TIMEOUT)


def initialize_demo() -> None:
    if not demo_enabled():
        return
    subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "db/alembic.ini", "upgrade", "head"],
        check=True,
    )
    subprocess.run([sys.executable, "-m", "db.seed"], check=True)


def main() -> int:
    app = os.environ.get("ENGINE_APP", "").strip()
    worker_module = os.environ.get("WORKER_MODULE", "").strip()
    if not app or not worker_module:
        print(
            "Set ENGINE_APP and WORKER_MODULE before starting Engine.", file=sys.stderr
        )
        return 1

    try:
        initialize_demo()
    except (ValueError, subprocess.CalledProcessError) as error:
        print(f"Demo initialization failed. {error}", file=sys.stderr)
        return 1

    shutdown_signal = None

    def request_shutdown(signum: int, _frame: object) -> None:
        nonlocal shutdown_signal
        shutdown_signal = signum

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    threads = gunicorn_threads()
    port = engine_port()
    commands = {
        "Gunicorn": [
            "gunicorn",
            "--bind",
            f"0.0.0.0:{port}",
            "--worker-class",
            "backend.bootstrap.ws_worker.WebSocketWorker",
            "--workers",
            "1",
            "--threads",
            str(threads),
            "--graceful-timeout",
            str(GUNICORN_GRACEFUL_TIMEOUT),
            app,
        ],
        "RQ dispatcher": [sys.executable, "-m", worker_module],
    }
    processes: Dict[str, subprocess.Popen] = {}
    try:
        for name, command in commands.items():
            if shutdown_signal is not None:
                return 0
            try:
                processes[name] = subprocess.Popen(command, start_new_session=True)
            except OSError:
                print(f"Could not start {name}.", file=sys.stderr)
                return 1
            print(f"Started {name} (PID {processes[name].pid}).", flush=True)

        while shutdown_signal is None:
            for name, process in processes.items():
                status = process.poll()
                if status is not None and shutdown_signal is None:
                    print(
                        f"{name} exited unexpectedly (status {status}).",
                        file=sys.stderr,
                    )
                    return 1
            time.sleep(ENGINE_POLL_INTERVAL)
        return 0
    finally:
        stop_processes(processes, shutdown_signal or signal.SIGTERM)


if __name__ == "__main__":
    raise SystemExit(main())
