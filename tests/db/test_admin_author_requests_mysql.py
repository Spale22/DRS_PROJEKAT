"""Real admin decisions, role changes, row locking, rollback and post-commit RQ jobs."""

from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Barrier, Event
import time

import pytest
from rq.job import Job
from rq.serializers import JSONSerializer
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.infra.notifications.email_reads import read_email_notification
from backend.infra.persistence.admin_author_requests import (
    SqlAlchemyAdminAuthorRequestUnitOfWork,
)
from backend.infra.persistence.models import RoleRequest, User
from backend.infra.redis.jobs import rq_queue
from backend.infra.redis.keys import redis_key
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.job_queue import JobState, QueueName, QueueUnavailable
from backend.services.mail import EmailKind
from backend.services.ranking_cache import Ranking
from tests.backend.integration.test_email_reads_mysql import smtp_server  # noqa: F401
from test_auth_sessions_mysql import (
    ORIGIN,
    PASSWORD,
    access_headers,
    login,
    refresh_headers,
    session_app,
)  # noqa: F401
from test_author_requests_mysql import PATH as OWN_PATH, submit
from test_registration_mysql import payload


PATH = "/api/v1/admin/author-requests"


def admin_client(app, database, email="admin@example.test"):
    client = app.test_client()
    response = client.post(
        "/api/v1/auth/register",
        headers={"Origin": ORIGIN},
        json=payload(email=email, password=PASSWORD),
    )
    assert response.status_code == 201
    with database.sessions.begin() as session:
        session.get(User, int(response.json["id"])).role = "admin"
    assert login(client, email=email).status_code == 200
    return client, response.json["id"]


@pytest.fixture
def review_app(session_app):
    app, client, database, redis = session_app
    assert login(client).status_code == 200
    admin, admin_id = admin_client(app, database)
    try:
        yield app, client, admin, admin_id, database, redis
    finally:
        # These review tests own the jobs and ranking invalidations they create.
        keys = [
            *redis.scan_iter(match="rq:*"),
            *redis.scan_iter(match=redis_key("rank:*")),
        ]
        if keys:
            redis.delete(*keys)


def decide(admin, request_id, decision="approved", **values):
    return admin.post(
        f"{PATH}/{request_id}/decision",
        json={"decision": decision, **values},
        headers=access_headers(admin),
    )


def test_approval_changes_role_atomically_and_existing_session_observes_fresh_sql_role(
    review_app,
):
    app, client, admin, admin_id, database, redis = review_app
    item = submit(client).json["request"]
    response = decide(admin, item["id"])
    assert (
        response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    )
    assert response.json["email_queued"] is True
    result = response.json["request"]
    assert result["status"] == "approved" and result["decided_by"] == admin_id
    assert result["decided_at"].endswith("Z") and result["rejection_reason"] is None
    assert result["requester"] == dict(
        id=app.config["TEST_USER_ID"],
        first_name="Nikola",
        last_name="Primer",
        email="user@example.test",
        role="author",
    )
    assert client.get("/api/v1/me").json["user"]["role"] == "author"
    assert (
        client.post("/api/v1/auth/refresh", headers=refresh_headers(client)).json[
            "user"
        ]["role"]
        == "author"
    )
    assert submit(client).status_code == 403
    with database.sessions() as session:
        user = session.get(User, int(app.config["TEST_USER_ID"]))
        assert user.auth_version == 1
        email = read_email_notification(
            session, EmailKind.ROLE_DECISION, int(item["id"])
        )
        assert email.recipient == "user@example.test" and "odobren" in email.subject
    queue = rq_queue(QueueName.EMAILS, redis)
    assert queue.count == 1
    job = Job.fetch(queue.job_ids[0], connection=redis, serializer=JSONSerializer)
    assert job.args == ["role_decision", int(item["id"])]
    assert decide(admin, item["id"]).status_code == 409 and queue.count == 1
    assert client.get(OWN_PATH).json["items"][0]["status"] == "approved"


def test_rejection_preserves_role_reason_and_allows_new_request(review_app):
    _, client, admin, admin_id, database, redis = review_app
    first = submit(client).json["request"]
    reason = "Dopunite podatke. <script>tekst</script>"
    response = decide(admin, first["id"], "rejected", reason="  " + reason + " \n")
    assert response.status_code == 200
    assert response.json["request"]["rejection_reason"] == reason
    assert response.json["request"]["decided_by"] == admin_id
    assert client.get("/api/v1/me").json["user"]["role"] == "fisher"
    assert submit(client).status_code == 201
    with database.sessions() as session:
        email = read_email_notification(
            session, EmailKind.ROLE_DECISION, int(first["id"])
        )
        assert reason in email.text and "odbijen" in email.subject
    assert rq_queue(QueueName.EMAILS, redis).count == 1


def test_admin_list_is_filtered_paginates_and_exposes_only_review_fields(review_app):
    _, client, admin, _, _, _ = review_app
    first = submit(client).json["request"]
    decide(admin, first["id"], "rejected", reason="Dopunite profil.")
    second = submit(client).json["request"]
    pending = admin.get(PATH + "?page_size=1")
    assert pending.status_code == 200 and pending.headers["Cache-Control"] == "no-store"
    assert pending.json["total"] == 1 and pending.json["items"][0]["id"] == second["id"]
    rejected = admin.get(PATH + "?status=rejected&page_size=1").json
    assert rejected["items"][0]["id"] == first["id"]
    assert set(rejected["items"][0]) == {
        "id",
        "status",
        "rejection_reason",
        "created_at",
        "decided_at",
        "decided_by",
        "requester",
    }
    assert set(rejected["items"][0]["requester"]) == {
        "id",
        "first_name",
        "last_name",
        "email",
        "role",
    }
    assert admin.get(PATH + "?status=rejected&page=2&page_size=1").json["items"] == []


def test_admin_only_and_csrf_origin_content_type_are_enforced(review_app):
    app, client, admin, _, database, _ = review_app
    request_id = submit(client).json["request"]["id"]
    guest = app.test_client()
    assert guest.get(PATH).status_code == 401
    assert (
        guest.post(
            f"{PATH}/{request_id}/decision",
            json={"decision": "approved"},
            headers={"Origin": ORIGIN},
        ).status_code
        == 401
    )
    for role in ("fisher", "author"):
        with database.sessions.begin() as session:
            session.get(User, int(app.config["TEST_USER_ID"])).role = role
        assert client.get(PATH).status_code == 403
        assert decide(client, request_id).status_code == 403
    path = f"{PATH}/{request_id}/decision"
    assert (
        admin.post(
            path, json={"decision": "approved"}, headers={"Origin": ORIGIN}
        ).status_code
        == 403
    )
    assert (
        admin.post(
            path,
            json={"decision": "approved"},
            headers={**access_headers(admin), "Origin": "https://other.test"},
        ).status_code
        == 403
    )
    assert (
        admin.post(path, data="text", headers=access_headers(admin)).status_code == 415
    )


def test_validation_missing_resource_and_query_parameters_never_mutate(review_app):
    _, client, admin, _, database, redis = review_app
    request_id = submit(client).json["request"]["id"]
    path = f"{PATH}/{request_id}/decision"
    for body in (
        {},
        {"decision": "pending"},
        {"decision": "rejected"},
        {"decision": "rejected", "reason": " \t\n"},
        {"decision": "rejected", "reason": "x" * 1001},
        {"decision": "approved", "reason": "x"},
        {"decision": "approved", "user_id": "1"},
        {"decision": "approved", "decided_by": "1"},
        {"decision": "approved", "auth_version": 3},
        [],
        None,
    ):
        assert (
            admin.post(
                path,
                data=json.dumps(body),
                content_type="application/json",
                headers=access_headers(admin),
            ).status_code
            == 422
        )
    for query in (
        "status=all",
        "status=pending&status=approved",
        "page=0",
        "page=true",
        "page=01",
        "page_size=51",
        "page=1&page=2",
        "user_id=1",
    ):
        assert admin.get(PATH + "?" + query).status_code == 422
    assert (
        admin.post(
            path + "?mode=approved",
            json={"decision": "approved"},
            headers=access_headers(admin),
        ).status_code
        == 422
    )
    for missing in ("999999", "0", "-1", "01", "18446744073709551616", "x"):
        assert decide(admin, missing).status_code == 404
    with database.sessions() as session:
        assert session.get(RoleRequest, int(request_id)).status == "pending"
    assert rq_queue(QueueName.EMAILS, redis).count == 0


def test_failed_commit_rolls_back_role_and_request_without_email(
    review_app, monkeypatch
):
    _, client, admin, _, database, redis = review_app
    request_id = submit(client).json["request"]["id"]

    def fail(_session):
        raise OperationalError("commit", {}, Exception("test failure"))

    event.listen(Session, "before_commit", fail)
    try:
        response = decide(admin, request_id)
    finally:
        event.remove(Session, "before_commit", fail)
    assert response.status_code == 503
    with database.sessions() as session:
        row = session.get(RoleRequest, int(request_id))
        assert (
            row.status == "pending"
            and row.decided_by is None
            and row.decided_at is None
        )
        assert session.get(User, row.user_id).role == "fisher"
    assert rq_queue(QueueName.EMAILS, redis).count == 0


def test_queue_failure_is_after_visible_commit_and_does_not_undo_decision(
    review_app, monkeypatch
):
    app, client, admin, _, database, redis = review_app
    request_id = submit(client).json["request"]["id"]
    generations = RedisRankingGenerations(redis)
    before = {ranking: generations.current(ranking) for ranking in Ranking}
    calls = []

    def fail(*args):
        with database.sessions() as session:
            row = session.get(RoleRequest, int(request_id))
            assert (
                row.status == "approved"
                and session.get(User, row.user_id).role == "author"
            )
        calls.append(args)
        raise QueueUnavailable()

    monkeypatch.setattr(app.extensions["job_queue"], "enqueue", fail)
    response = decide(admin, request_id)
    assert response.status_code == 200 and response.json["email_queued"] is False
    assert len(calls) == 1 and calls[0] == (
        QueueName.EMAILS,
        "role_decision",
        int(request_id),
    )
    assert all(generations.current(ranking) > before[ranking] for ranking in Ranking)


def test_competing_admins_make_exactly_one_decision_and_enqueue_one_email(review_app):
    app, client, admin, _, database, redis = review_app
    second, _ = admin_client(app, database, "second-admin@example.test")
    request_id = submit(client).json["request"]["id"]
    barrier = Barrier(2)

    def attempt(actor, decision):
        barrier.wait(timeout=5)
        return decide(
            actor,
            request_id,
            decision,
            **({"reason": "Nedovoljno podataka."} if decision == "rejected" else {}),
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(attempt, actor, decision)
            for actor, decision in ((admin, "approved"), (second, "rejected"))
        ]
        responses = [future.result(timeout=10) for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(
        response.json["request"]
        for response in responses
        if response.status_code == 200
    )
    with database.sessions() as session:
        row = session.get(RoleRequest, int(request_id))
        assert (
            row.status == winner["status"]
            and str(row.decided_by) == winner["decided_by"]
        )
        assert session.get(User, row.user_id).role == (
            "author" if row.status == "approved" else "fisher"
        )
    assert rq_queue(QueueName.EMAILS, redis).count == 1


def test_waiting_decision_rechecks_admin_version_after_actual_row_lock(review_app):
    app, client, admin, admin_id, database, redis = review_app
    request_id = submit(client).json["request"]["id"]
    waiting = Event()

    def on_query(_connection, _cursor, statement, _params, _context, _many):
        if "FOR UPDATE" in statement and "users" in statement:
            waiting.set()

    application_engine = app.extensions["database"].engine
    event.listen(application_engine, "before_cursor_execute", on_query)
    try:
        with database.sessions.begin() as blocker:
            admin_row = blocker.scalar(
                select(User).where(User.id == int(admin_id)).with_for_update()
            )
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(decide, admin, request_id)
                assert waiting.wait(3)
                admin_row.auth_version += 1
                blocker.commit()
                response = future.result(timeout=8)
    finally:
        event.remove(application_engine, "before_cursor_execute", on_query)
    assert response.status_code == 401
    with database.sessions() as session:
        assert session.get(RoleRequest, int(request_id)).status == "pending"
    assert rq_queue(QueueName.EMAILS, redis).count == 0


def test_stale_identity_map_does_not_bypass_current_request_state(review_app):
    _, client, admin, admin_id, database, _ = review_app
    request_id = submit(client).json["request"]["id"]
    with SqlAlchemyAdminAuthorRequestUnitOfWork(database.sessions) as stale:
        kept = stale.session.get(RoleRequest, int(request_id))
        assert kept.status == "pending"
        assert (
            decide(
                admin, request_id, "rejected", reason="Dopunite podatke."
            ).status_code
            == 200
        )
        from backend.services.errors import Conflict

        with pytest.raises(Conflict):
            stale.requests.decide(
                CurrentUser(admin_id, "admin", "sid", 1), request_id, "approved", None
            )
        assert kept.status == "rejected"


def test_changed_requester_role_prevents_approval_without_overwriting_role(review_app):
    app, client, admin, _, database, redis = review_app
    request_id = submit(client).json["request"]["id"]
    with database.sessions.begin() as session:
        session.get(User, int(app.config["TEST_USER_ID"])).role = "admin"
    assert decide(admin, request_id).status_code == 409
    with database.sessions() as session:
        assert session.get(RoleRequest, int(request_id)).status == "pending"
        assert session.get(User, int(app.config["TEST_USER_ID"])).role == "admin"
    assert rq_queue(QueueName.EMAILS, redis).count == 0


def test_simultaneous_creation_and_approval_share_requester_lock(review_app):
    _, client, admin, _, database, redis = review_app
    request_id = submit(client).json["request"]["id"]
    barrier = Barrier(2)

    def approve():
        barrier.wait(timeout=5)
        return decide(admin, request_id)

    def create():
        barrier.wait(timeout=5)
        return submit(client)

    with ThreadPoolExecutor(max_workers=2) as executor:
        approval, creation = executor.submit(approve), executor.submit(create)
        assert approval.result(timeout=10).status_code == 200
        assert creation.result(timeout=10).status_code in (401, 403, 409)
    with database.sessions() as session:
        rows = session.scalars(select(RoleRequest)).all()
        assert len(rows) == 1 and rows[0].status == "approved"
    assert rq_queue(QueueName.EMAILS, redis).count == 1


def test_real_decision_endpoints_dispatch_both_emails_to_smtp(
    review_app, smtp_server, tmp_path, monkeypatch
):
    app, client, admin, _, database, redis = review_app
    jobs = []
    original_enqueue = app.extensions["job_queue"].enqueue

    def record_job(*args):
        job_id = original_enqueue(*args)
        jobs.append(job_id)
        return job_id

    monkeypatch.setattr(app.extensions["job_queue"], "enqueue", record_job)
    env = dict(
        os.environ,
        APP_ENV="test",
        LOG_LEVEL="INFO",
        DATABASE_URL=database.engine.url.render_as_string(hide_password=False),
        REDIS_URL=os.environ["TEST_REDIS_URL"],
        **smtp_server.env,
    )
    log_path = tmp_path / "admin-decision-dispatcher.log"
    with (
        log_path.open("w") as output,
        subprocess.Popen(
            [sys.executable, "-m", "backend.worker"],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as dispatcher,
    ):
        try:
            first = submit(client).json["request"]["id"]
            assert (
                decide(
                    admin, first, "rejected", reason="Dopunite podatke za autora."
                ).status_code
                == 200
            )
            second = submit(client).json["request"]["id"]
            assert decide(admin, second).status_code == 200
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                assert dispatcher.poll() is None, log_path.read_text()
                states = [app.extensions["job_queue"].status(job_id) for job_id in jobs]
                if states == [JobState.FINISHED, JobState.FINISHED]:
                    break
                time.sleep(0.05)
            assert states == [JobState.FINISHED, JobState.FINISHED], (
                log_path.read_text()
            )
            received = {}
            for job_id in jobs:
                job = Job.fetch(job_id, connection=redis, serializer=JSONSerializer)
                assert (
                    len({os.getpid(), dispatcher.pid, job.return_value()["child_pid"]})
                    == 3
                )
                recipient, raw_message = smtp_server.deliveries.get_nowait()
                assert recipient == b"user@example.test"
                message = BytesParser(policy=policy.default).parsebytes(raw_message)
                received[str(message["Subject"])] = message.get_body().get_content()
            assert (
                "Dopunite podatke za autora."
                in received["Zahtev za ulogu autora je odbijen"]
            )
            assert "odobren" in received["Zahtev za ulogu autora je odobren"]
            assert smtp_server.deliveries.empty() and smtp_server.rejections.empty()
        finally:
            if dispatcher.poll() is None:
                dispatcher.terminate()
                try:
                    dispatcher.wait(timeout=22)
                except subprocess.TimeoutExpired:
                    os.killpg(dispatcher.pid, signal.SIGKILL)
                    dispatcher.wait(timeout=2)
