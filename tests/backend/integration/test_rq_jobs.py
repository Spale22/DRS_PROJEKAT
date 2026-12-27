import multiprocessing
import os
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from redis.client import Pipeline
from rq import Worker
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.results import Result
from rq.serializers import JSONSerializer
from rq.worker import DequeueStrategy

from backend.bootstrap import engine_health
from backend.bootstrap.config import RQ_IDLE_HEARTBEAT_LIMIT, JobSettings, RedisSettings
from backend.bootstrap.engine_health import dispatcher_is_ready
from backend.bootstrap.jobs import JOB_HANDLERS, JobHandler
from backend.bootstrap.redis import build_redis
from backend.infra.redis.jobs import RqJobQueue, rq_queue
from backend.infra.redis.keys import redis_key
from backend.services.job_queue import JobState, QueueFull, QueueName
from backend.worker.__main__ import build_dispatcher


# The deadline includes spawn/import startup, before the handler starts waiting.
REPORT_CHILD_TIMEOUT = 10


@pytest.mark.parametrize("release", ["dequeue", "expiry"])
def test_atomic_queue_admission(rq_redis, monkeypatch, release):
    name = QueueName.WEATHER
    target = rq_queue(name, rq_redis)
    settings = JobSettings(weather=replace(JobSettings.weather, waiting_limit=1))
    adapter = RqJobQueue(rq_redis, settings=settings)
    candidates = [uuid4().hex for _ in range(4)]
    replacement = uuid4().hex
    barrier = Barrier(len(candidates), timeout=5)
    original_llen = Pipeline.llen

    def simultaneous_reads(pipe, key):
        count = original_llen(pipe, key)
        if key == target.key and count == 0:
            barrier.wait()
        return count

    def submit(job_id):
        try:
            return adapter.enqueue(name, 12, 4, job_id=job_id)
        except QueueFull:
            return None

    try:
        # Force every producer to observe the same free slot before any can commit.
        with monkeypatch.context() as patch:
            patch.setattr(Pipeline, "llen", simultaneous_reads)
            with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
                results = list(pool.map(submit, candidates))
        (winner,) = [result for result in results if result is not None]
        assert target.job_ids == [winner]
        for job_id in candidates:
            assert rq_redis.exists(Job.key_for(job_id)) == (job_id == winner)

        if release == "dequeue":
            assert rq_redis.lpop(target.key) == winner.encode()
        else:
            rq_redis.pexpire(Job.key_for(winner), 1)
            deadline = time.monotonic() + 2
            while rq_redis.exists(Job.key_for(winner)) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not rq_redis.exists(Job.key_for(winner))
            assert target.count == 1
        assert submit(replacement) == replacement
        assert target.job_ids == [replacement]
    finally:
        for job_id in [*candidates, replacement]:
            target.remove(job_id)
            rq_redis.delete(Job.key_for(job_id))


def _probe_job(resources, key, behavior):
    resources.redis.rpush(redis_key(key), resources.job_id)
    resources.redis.expire(redis_key(key), 60)
    if behavior == "wait":
        resources.cache.set(
            f"{key}:report_pid", str(os.getpid()).encode(), ttl_seconds=60
        )
        time.sleep(30)
    if behavior == "gate":
        deadline = time.monotonic() + 8
        while resources.cache.get(f"{key}:gate") is None:
            if time.monotonic() >= deadline:
                raise RuntimeError("Gate expired.")
            time.sleep(0.05)


def _record_failure(redis, job_id, key, _behavior):
    redis.set(redis_key(f"{key}:failure"), f"{job_id}:{os.getpid()}", ex=60)


def _dispatch_for_test():
    for name in QueueName:
        JOB_HANDLERS[name] = JobHandler(_probe_job, _record_failure)
    os.environ["RQ_REPORTS_CHILD_TIMEOUT"] = str(REPORT_CHILD_TIMEOUT)
    with build_redis(RedisSettings.from_env()) as connection:
        build_dispatcher(connection).work(
            burst=True, dequeue_strategy=DequeueStrategy.ROUND_ROBIN
        )


def test_rq_json_round_robin_status_ttls_and_timeout(rq_redis):
    adapter = RqJobQueue(rq_redis, settings=JobSettings())
    key = f"test:jobs:{uuid4().hex}"
    jobs = []
    dispatcher = multiprocessing.get_context("spawn").Process(target=_dispatch_for_test)
    try:
        for name, behavior, ttl, timeout in (
            (QueueName.EMAILS, "gate", 1800, 20),
            (QueueName.EMAILS, "fast", 1800, 20),
            (QueueName.WEATHER, "fast", 120, 30),
            (QueueName.REPORTS, "wait", 300, 60),
            (QueueName.WEATHER, "expired", 120, 30),
        ):
            job_id = uuid4().hex
            assert adapter.enqueue(name, key, behavior, job_id=job_id) == job_id
            job = Job.fetch(job_id, connection=rq_redis, serializer=JSONSerializer)
            jobs.append(job)
            assert list(job.args) == [key, behavior]
            assert job.result_ttl == job.failure_ttl == 600
            assert job.timeout == timeout
            assert 0 < rq_redis.pttl(job.key) <= ttl * 1000
            assert adapter.status(job_id) is JobState.QUEUED

        first, second, weather, report, expired = jobs
        rq_redis.pexpire(expired.key, 1)
        dispatcher.start()
        dispatcher_pid = dispatcher.pid
        deadline = time.monotonic() + 10
        while not rq_redis.exists(redis_key(key)) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert rq_redis.exists(redis_key(key))
        assert adapter.status(first.id) is JobState.STARTED
        assert adapter.status(weather.id) is JobState.QUEUED
        assert adapter.status(expired.id) is None
        rq_redis.set(redis_key(f"{key}:gate"), "go", ex=60)
        # Allow all four jobs to spawn, including the deliberately timed-out one.
        dispatcher.join(60)
        assert dispatcher.exitcode == 0
        assert rq_redis.lrange(redis_key(key), 0, -1) == [
            job.id.encode() for job in (first, weather, report, second)
        ]
        for job in (first, weather, second):
            assert adapter.status(job.id) is JobState.FINISHED
            child_pid = job.return_value()["child_pid"]
            assert len({os.getpid(), dispatcher_pid, child_pid}) == 3
        assert adapter.status(report.id) is JobState.FAILED
        report_result = report.latest_result()
        assert report_result is not None
        assert "ChildTimedOut" in report_result.exc_string
        assert (
            rq_redis.get(redis_key(f"{key}:failure"))
            == f"{report.id}:{dispatcher_pid}".encode()
        )
        report_pid = rq_redis.get(redis_key(f"{key}:report_pid"))
        assert report_pid is not None
        with pytest.raises(ProcessLookupError):
            os.kill(int(report_pid), 0)
        for job in (first, second, weather, report):
            assert 0 < rq_redis.pttl(job.key) <= 600_000
    finally:
        if dispatcher.pid is not None and dispatcher.is_alive():
            dispatcher.join(10)
            if dispatcher.is_alive():
                dispatcher.kill()
                dispatcher.join(2)
        dispatcher.close()
        for job in jobs:
            rq_queue(QueueName(job.origin), rq_redis).remove(job.id)
            try:
                job.refresh()
            except NoSuchJobError:
                continue
            job.delete()
            rq_redis.delete(Result.get_key(job.id))
        rq_redis.delete(
            *(
                redis_key(f"{key}{suffix}")
                for suffix in ("", ":gate", ":failure", ":report_pid")
            )
        )


def _check_stalled_dispatcher(worker, state, limit, log_path):
    # Only pause the dispatcher started by this test's Engine.
    pid = worker.pid
    assert f"Started RQ dispatcher (PID {pid})." in log_path.read_text()
    assert dispatcher_is_ready()
    os.kill(pid, signal.SIGSTOP)
    try:
        deadline = time.monotonic() + limit + 3
        while dispatcher_is_ready():
            assert time.monotonic() < deadline, log_path.read_text()
            time.sleep(0.1)
        worker.refresh()
        assert worker.get_state() == state
        assert worker.connection.ttl(worker.key) > 0
        age = (datetime.now(timezone.utc) - worker.last_heartbeat).total_seconds()
        assert limit < age < limit + 3
        print(f"{state} dispatcher rejected at heartbeat age {age:.2f}s")
    finally:
        os.kill(pid, signal.SIGCONT)

    deadline = time.monotonic() + 8
    while not dispatcher_is_ready():
        assert time.monotonic() < deadline, log_path.read_text()
        time.sleep(0.1)


@pytest.mark.parametrize("stall", ["idle", "busy"])
def test_engine_dispatcher_idle_and_shutdown_with_mysql_child(
    rq_redis, tmp_path, monkeypatch, stall
):
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("Set TEST_DATABASE_URL to a disposable MySQL database.")

    if stall == "busy":
        # Keep the child deadline short while measuring the deployed 60 s probe limit.
        monkeypatch.setenv("RQ_WEATHER_CHILD_TIMEOUT", "15")
        monkeypatch.setenv("RQ_WEATHER_EXECUTION_TIMEOUT", "18")
    settings = JobSettings.from_env()
    adapter = RqJobQueue(rq_redis, settings=settings)
    key = f"test:engine:{uuid4().hex}"
    job_id = uuid4().hex
    test_dir = Path(__file__).resolve().parent
    env = dict(
        os.environ,
        ENGINE_APP="backend.bootstrap.app:create_app()",
        ENGINE_PORT="0",
        WORKER_MODULE="rq_engine_probe",
        PYTHONPATH=os.pathsep.join(
            filter(None, (str(test_dir), os.environ.get("PYTHONPATH")))
        ),
    )
    log_path = tmp_path / "engine.log"
    with log_path.open("w") as log_file:
        engine = subprocess.Popen(
            [sys.executable, "-m", "backend.bootstrap.engine"],
            cwd=test_dir.parents[2],
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )

    queue = rq_queue(QueueName.WEATHER, rq_redis)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not dispatcher_is_ready():
            assert engine.poll() is None, log_path.read_text()
            time.sleep(0.05)
        assert dispatcher_is_ready(), log_path.read_text()
        (worker,) = Worker.all(connection=rq_redis)
        dispatcher_pid = worker.pid
        assert dispatcher_pid

        if stall == "idle":
            # Normal blocking dequeues must keep renewing the idle heartbeat.
            deadline = time.monotonic() + RQ_IDLE_HEARTBEAT_LIMIT + 1
            while time.monotonic() < deadline:
                assert engine.poll() is None, log_path.read_text()
                assert dispatcher_is_ready(), log_path.read_text()
                time.sleep(0.2)
            _check_stalled_dispatcher(worker, stall, RQ_IDLE_HEARTBEAT_LIMIT, log_path)

        adapter.enqueue(QueueName.WEATHER, key, job_id=job_id)
        deadline = time.monotonic() + 10
        result = None
        while result is None and time.monotonic() < deadline:
            assert engine.poll() is None, log_path.read_text()
            assert adapter.status(job_id) is not JobState.FAILED, log_path.read_text()
            result = rq_redis.get(redis_key(key))
            if result is None:
                time.sleep(0.05)
        assert result is not None, log_path.read_text()
        value, child_pid = map(int, result.split(b":"))
        assert value == 1
        assert len({os.getpid(), dispatcher_pid, child_pid}) == 3
        assert adapter.status(job_id) is JobState.STARTED
        os.kill(child_pid, 0)

        if stall == "busy":
            for _ in range(RQ_IDLE_HEARTBEAT_LIMIT + 1):
                assert adapter.status(job_id) is JobState.STARTED
                assert dispatcher_is_ready()
                os.kill(child_pid, 0)
                time.sleep(1)
            _check_stalled_dispatcher(
                worker, stall, engine_health.RQ_BUSY_HEARTBEAT_LIMIT, log_path
            )
            assert adapter.status(job_id) is JobState.FAILED
            with pytest.raises(ProcessLookupError):
                os.kill(child_pid, 0)

        engine.send_signal(signal.SIGTERM)
        assert engine.wait(timeout=15) == 0, log_path.read_text()
        for pid in (dispatcher_pid, child_pid):
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
        assert not dispatcher_is_ready()
        assert adapter.status(job_id) is JobState.FAILED
    finally:
        if engine.poll() is None:
            engine.terminate()
            try:
                engine.wait(timeout=15)
            except subprocess.TimeoutExpired:
                engine.kill()
                engine.wait(timeout=2)
        queue.remove(job_id)
        try:
            job = Job.fetch(job_id, connection=rq_redis, serializer=JSONSerializer)
        except NoSuchJobError:
            pass
        else:
            job.delete()
            rq_redis.delete(Result.get_key(job_id))
        rq_redis.delete(redis_key(key))
