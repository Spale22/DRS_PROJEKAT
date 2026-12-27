import multiprocessing
import os
import time
from datetime import date

import pytest
from rq.job import Job
from rq.results import Result
from rq.serializers import JSONSerializer
from rq.worker import DequeueStrategy
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.redis import build_redis
from backend.infra.persistence.models import Catch, FishSpecies, User
from backend.infra.persistence.report_statistics import SqlAlchemySiteStatistics
from backend.infra.redis.jobs import rq_queue
from backend.infra.redis.keys import redis_key
from backend.services.job_queue import JobState, QueueName, QueueUnavailable
from backend.services.report_pdf import REPORT_JOB_KIND
from backend.services.report_statistics import SiteStatistics
from backend.worker.__main__ import build_dispatcher
from test_auth_sessions_mysql import access_headers, login, session_app  # noqa: F401
from test_catch_api_mysql import _make_catch_location
from test_catch_queries_mysql import catch_data  # noqa: F401
from test_users import profile


BASE = "/api/v1/admin"


def _dispatch():
    with build_redis(RedisSettings.from_env()) as redis:
        build_dispatcher(redis).work(
            burst=True, dequeue_strategy=DequeueStrategy.ROUND_ROBIN
        )


def test_admin_statistics_with_catches_ratings_and_orphans(session_app, catch_data):
    app, client, database, _ = session_app
    assert client.get(BASE + "/statistics").status_code == 401
    assert login(client).status_code == 200
    assert client.get(BASE + "/statistics").status_code == 403
    with database.sessions.begin() as session:
        session.get(User, int(app.config["TEST_USER_ID"])).role = "admin"
    assert login(client).status_code == 200
    response = client.get(BASE + "/statistics")
    assert response.status_code == 200
    assert response.json == {
        "authors": 2,
        "fishers": 1,
        "total_users": 3,
        "locations": 5,
        "total_catches": 8,
        "most_common_species": {
            "species_id": str(catch_data["carp"]),
            "species_name": "Carp",
            "catch_count": 4,
        },
    }


@pytest.mark.mysql_only
def test_statistics_use_one_snapshot_during_first_catch_commit(user_database):
    with user_database.engine.connect() as reader:
        assert reader.get_isolation_level() == "READ COMMITTED"
        statistics = SqlAlchemySiteStatistics(sessionmaker(bind=reader))
        reads = []

        @event.listens_for(reader, "after_cursor_execute")
        def commit_after_first_read(conn, cursor, statement, parameters, context, many):
            if not statement.lstrip().upper().startswith("SELECT"):
                return
            reads.append(statement)
            if len(reads) != 1:
                return
            with user_database.sessions.begin() as writer:
                location = _make_catch_location(writer, "First river")
                species = FishSpecies(name="Carp")
                writer.add(species)
                writer.flush()
                writer.add(
                    Catch(
                        location_id=int(location),
                        species_id=species.id,
                        weight_kg=2,
                        length_cm=30,
                        caught_on=date(2026, 1, 1),
                    )
                )

        assert statistics.read() == SiteStatistics(0, 0, 0, 0, None)
        assert len(reads) == 1
        current = statistics.read()
        assert current.locations == current.total_catches == 1
        assert current.most_common_species is not None
        assert current.most_common_species.species_name == "Carp"
        assert current.most_common_species.catch_count == 1
        assert len(reads) == 2


def test_request_returns_unavailable_if_the_queue_rejects_it(session_app, monkeypatch):
    app, client, database, _ = session_app
    with database.sessions.begin() as session:
        session.get(User, int(app.config["TEST_USER_ID"])).role = "admin"
    assert login(client).status_code == 200

    def unavailable(*args):
        raise QueueUnavailable()

    monkeypatch.setattr(app.extensions["job_queue"], "enqueue", unavailable)
    response = client.post(BASE + "/reports", headers=access_headers(client))
    assert response.status_code == 503
    assert "id" not in response.json


def test_report_lifecycle_through_the_real_dispatcher(
    session_app, catch_data, monkeypatch
):
    app, requester, database, redis = session_app
    assert not rq_queue(QueueName.REPORTS, redis).count
    assert not rq_queue(QueueName.EMAILS, redis).count
    assert not rq_queue(QueueName.WEATHER, redis).count
    monkeypatch.setenv("REPORT_FONT_PATH", "")
    monkeypatch.setenv(
        "DATABASE_URL", database.engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("REDIS_URL", os.environ["TEST_REDIS_URL"])
    requester_id = app.config["TEST_USER_ID"]
    other_email = "reports-other@example.test"
    with database.sessions.begin() as session:
        admin = session.get(User, int(requester_id))
        admin.role = "admin"
        other_admin = User(
            **profile(
                email=other_email, role="admin", password_hash=admin.password_hash
            )
        )
        session.add(other_admin)
        session.get(User, catch_data["author"]).first_name = "Đorđe"
        session.flush()
        other_id = other_admin.id

    assert login(requester).status_code == 200
    assert requester.post(BASE + "/reports").status_code in (401, 403)
    other = app.test_client()
    assert login(other, email=other_email).status_code == 200

    jobs = []
    dispatcher = multiprocessing.get_context("spawn").Process(target=_dispatch)
    try:
        created = requester.post(
            BASE + "/reports",
            headers=access_headers(requester),
            json={"requested_by": "999999"},
        )
        assert created.status_code == 202
        report_id = created.json["id"]
        jobs.append((QueueName.REPORTS, report_id))
        path = BASE + "/reports/" + report_id
        assert requester.get(path).json == {"id": report_id, "status": "queued"}
        assert requester.get(path + "/download").status_code == 409
        assert other.get(path).status_code == 404
        assert other.get(path + "/download").status_code == 404

        queue = app.extensions["job_queue"]
        wrong_kind_id = queue.enqueue(QueueName.REPORTS, "other_kind", requester_id)
        jobs.append((QueueName.REPORTS, wrong_kind_id))
        assert requester.get(BASE + "/reports/" + wrong_kind_id).status_code == 404
        rq_queue(QueueName.REPORTS, redis).remove(wrong_kind_id)

        wrong_queue_id = queue.enqueue(QueueName.EMAILS, REPORT_JOB_KIND, requester_id)
        jobs.append((QueueName.EMAILS, wrong_queue_id))
        assert requester.get(BASE + "/reports/" + wrong_queue_id).status_code == 404
        rq_queue(QueueName.EMAILS, redis).remove(wrong_queue_id)

        failed = other.post(BASE + "/reports", headers=access_headers(other))
        assert failed.status_code == 202
        failed_id = failed.json["id"]
        jobs.append((QueueName.REPORTS, failed_id))
        with database.sessions.begin() as session:
            session.get(User, other_id).role = "fisher"

        dispatcher.start()
        dispatcher.join(20)
        assert dispatcher.exitcode == 0
        assert requester.get(path).json == {"id": report_id, "status": "finished"}
        job = Job.fetch(report_id, connection=redis, serializer=JSONSerializer)
        assert len({os.getpid(), dispatcher.pid, job.return_value()["child_pid"]}) == 3
        assert queue.status(failed_id) is JobState.FAILED
        assert not redis.exists(redis_key(f"pdf:{failed_id}"))

        response = requester.get(path + "/download")
        assert response.status_code == 200
        assert response.mimetype == "application/pdf"
        assert response.headers["Cache-Control"] == "no-store"
        assert response.data.startswith(b"%PDF-")
        assert b"/ToUnicode" in response.data
        key = redis_key(f"pdf:{report_id}")
        assert 0 < redis.ttl(key) <= 600
        redis.delete(key)
        assert requester.get(path + "/download").status_code == 404

        with database.sessions.begin() as session:
            session.get(User, int(requester_id)).role = "fisher"
        assert requester.get(path).status_code == 403
    finally:
        if dispatcher.pid is not None and dispatcher.is_alive():
            dispatcher.kill()
            dispatcher.join(2)
        dispatcher.close()
        for queue_name, job_id in jobs:
            rq_queue(queue_name, redis).remove(job_id)
            redis.delete(
                Job.key_for(job_id), Result.get_key(job_id), redis_key(f"pdf:{job_id}")
            )


def test_report_status_and_pdf_expire_naturally_then_regenerate(
    session_app, catch_data, monkeypatch
):
    app, client, database, redis = session_app
    monkeypatch.setenv(
        "DATABASE_URL", database.engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("REDIS_URL", os.environ["TEST_REDIS_URL"])
    monkeypatch.setenv("REPORT_FONT_PATH", "")
    requester_id = app.config["TEST_USER_ID"]
    with database.sessions.begin() as session:
        session.get(User, int(requester_id)).role = "admin"
        session.get(User, catch_data["author"]).first_name = "Đorđe"
    assert login(client).status_code == 200

    dispatcher_processes = []
    job_ids = []

    def run_dispatcher():
        process = multiprocessing.get_context("spawn").Process(target=_dispatch)
        dispatcher_processes.append(process)
        process.start()
        process.join(20)
        assert process.exitcode == 0

    try:
        first = client.post(BASE + "/reports", headers=access_headers(client))
        assert first.status_code == 202
        first_id = first.json["id"]
        job_ids.append(first_id)
        first_path = BASE + "/reports/" + first_id
        assert client.get(first_path).json == {"id": first_id, "status": "queued"}
        run_dispatcher()
        assert client.get(first_path).json == {"id": first_id, "status": "finished"}
        assert client.get(first_path + "/download").status_code == 200

        pdf_key = redis_key(f"pdf:{first_id}")
        assert redis.exists(Job.key_for(first_id))
        assert redis.exists(pdf_key)
        redis.expire(Job.key_for(first_id), 2)
        redis.expire(pdf_key, 2)
        deadline = time.monotonic() + 5
        while (
            redis.exists(Job.key_for(first_id)) or redis.exists(pdf_key)
        ) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not redis.exists(Job.key_for(first_id))
        assert not redis.exists(pdf_key)
        assert client.get(first_path).status_code == 404
        assert client.get(first_path + "/download").status_code == 404

        second = client.post(BASE + "/reports", headers=access_headers(client))
        assert second.status_code == 202
        second_id = second.json["id"]
        job_ids.append(second_id)
        second_path = BASE + "/reports/" + second_id
        run_dispatcher()
        assert client.get(second_path).json == {"id": second_id, "status": "finished"}
        response = client.get(second_path + "/download")
        assert response.status_code == 200
        assert response.mimetype == "application/pdf"
        assert response.data.startswith(b"%PDF-")
    finally:
        for process in dispatcher_processes:
            if process.pid is not None and process.is_alive():
                process.kill()
                process.join(2)
            process.close()
        queue = rq_queue(QueueName.REPORTS, redis)
        for job_id in job_ids:
            queue.remove(job_id)
            redis.delete(
                Job.key_for(job_id), Result.get_key(job_id), redis_key(f"pdf:{job_id}")
            )
