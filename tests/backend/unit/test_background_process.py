import logging
import multiprocessing
import os
import signal
import time

import pytest
import rq
from redis import Redis
from redis.exceptions import ConnectionError
from rq.serializers import JSONSerializer
from rq.timeouts import JobTimeoutException, UnixSignalDeathPenalty

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.jobs import RqJobQueue
from backend.services.job_queue import QueueFull, QueueName, QueueUnavailable
from backend.worker.__main__ import build_dispatcher
from backend.worker.runner import ChildFailed, ChildTimedOut, run_child


def _record_pid(_job_id, filename):
    with open(filename, "w") as output:
        output.write(str(os.getpid()))


def _dispatch_probe(output, filename):
    child_pid = run_child(_record_pid, "pid-probe", (filename,), timeout=5)
    with output:
        output.send((os.getpid(), child_pid))


def _ignore_terminate(_job_id, filename):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _record_pid(_job_id, filename)
    time.sleep(30)


def _exit_without_result(_job_id, code):
    os._exit(code)


def _raise_in_child(_job_id):
    raise ValueError("Private exception details")


def test_api_dispatcher_and_job_have_distinct_pids(tmp_path):
    context = multiprocessing.get_context("spawn")
    pid_file = tmp_path / "pid"
    receiver, sender = context.Pipe(duplex=False)
    with receiver, sender:
        dispatcher = context.Process(target=_dispatch_probe, args=(sender, pid_file))
        dispatcher.start()
        sender.close()
        try:
            assert receiver.poll(10)
            dispatcher_pid, child_pid = receiver.recv()
            dispatcher.join(2)
            assert dispatcher.exitcode == 0
            assert dispatcher.pid == dispatcher_pid
            assert int(pid_file.read_text()) == child_pid
            assert len({os.getpid(), dispatcher_pid, child_pid}) == 3
        finally:
            if dispatcher.is_alive():
                dispatcher.kill()
                dispatcher.join(2)
            dispatcher.close()


def test_timeout_kills_and_reaps_child_ignoring_terminate(tmp_path, caplog):
    pid_file = tmp_path / "pid"
    with caplog.at_level(logging.INFO), pytest.raises(ChildTimedOut):
        run_child(_ignore_terminate, "timeout", (pid_file,), timeout=2)
    pid = int(pid_file.read_text())
    assert f"child_pid={pid} exit_code={-signal.SIGKILL}" in caplog.text
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_rq_execution_timeout_still_reaps_child(tmp_path):
    pid_file = tmp_path / "pid"
    with pytest.raises(JobTimeoutException), UnixSignalDeathPenalty(2, JobTimeoutException):
        run_child(_ignore_terminate, "rq-timeout", (pid_file,), timeout=10)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


@pytest.mark.parametrize(
    ("target", "args", "message"),
    [
        (_raise_in_child, (), "reported failure"),
        (_exit_without_result, (4,), "code 4"),
        (_exit_without_result, (0,), "did not confirm success"),
    ],
)
def test_child_failure_and_missing_result(target, args, message):
    with pytest.raises(ChildFailed, match=message):
        run_child(target, "failure", args, timeout=5)


def test_locked_rq_dispatcher_configuration(monkeypatch):
    assert rq.__version__ == "2.6.0"
    with build_redis(RedisSettings("redis://localhost:6379/0")) as redis:
        worker_names = []
        monkeypatch.setattr(redis, "client_setname", worker_names.append)
        monkeypatch.setattr(
            redis, "client_list", lambda: [{"name": worker_names[-1], "addr": "localhost"}]
        )
        worker = build_dispatcher(redis)
        assert isinstance(worker, rq.SimpleWorker)
        assert worker.serializer is JSONSerializer
        assert [queue.name for queue in worker.queues] == ["emails", "weather", "reports"]
        assert worker.worker_ttl > 60
        assert redis.connection_pool.connection_kwargs["socket_timeout"] > worker.dequeue_timeout


def test_queue_full_before_enqueue(monkeypatch):
    with Redis() as redis:
        queue = RqJobQueue(redis)
        monkeypatch.setattr(redis, "llen", lambda _key: 100)
        with pytest.raises(QueueFull):
            queue.enqueue(QueueName.WEATHER, 12, 4)


def test_redis_failure_maps_to_unavailable(monkeypatch):
    def unavailable(*_args):
        raise ConnectionError("Connection details")

    with Redis() as redis:
        queue = RqJobQueue(redis)
        monkeypatch.setattr(redis, "llen", unavailable)
        monkeypatch.setattr(redis, "hgetall", unavailable)
        with pytest.raises(QueueUnavailable, match="temporarily unavailable"):
            queue.enqueue(QueueName.WEATHER, 12, 4)
        with pytest.raises(QueueUnavailable, match="temporarily unavailable"):
            queue.status("test")
