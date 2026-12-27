import base64
import os
import signal
import ssl
import subprocess
import sys
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path
from queue import Queue
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread

import pytest
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.results import Result
from rq.serializers import JSONSerializer
from sqlalchemy import text

from backend.bootstrap.config import DatabaseSettings, JobSettings, database_url
from backend.infra.notifications.email_reads import read_email_notification
from backend.infra.persistence.database import Database, build_engine
from backend.infra.persistence.unit_of_work import SqlAlchemyUnitOfWork
from backend.infra.redis.jobs import RqJobQueue, rq_queue
from backend.services.email_queue import enqueue_email
from backend.services.job_queue import JobState, QueueName
from backend.services.mail import EmailKind


@pytest.fixture
def email_database():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a disposable MySQL database.")

    engine = build_engine(database_url(url), settings=DatabaseSettings())
    database = Database(engine)
    created_tables = []
    try:
        with engine.begin() as connection:
            # The dispatcher child must see the fixtures from its own connection.
            for table, columns in (
                (
                    "users",
                    """
                    id BIGINT PRIMARY KEY, email VARCHAR(254), first_name VARCHAR(100),
                    last_name VARCHAR(100)
                """,
                ),
                (
                    "role_requests",
                    """
                    id BIGINT PRIMARY KEY, user_id BIGINT, status VARCHAR(16),
                    rejection_reason VARCHAR(1000)
                """,
                ),
                (
                    "locations",
                    "id BIGINT PRIMARY KEY, author_id BIGINT, name VARCHAR(150)",
                ),
                (
                    "comments",
                    """
                    id BIGINT PRIMARY KEY, location_id BIGINT, user_id BIGINT,
                    title VARCHAR(150), body TEXT
                """,
                ),
            ):
                connection.exec_driver_sql(f"CREATE TABLE {table} ({columns})")
                created_tables.append(table)

            for statement in (
                """INSERT INTO users VALUES
                    (1, 'author@example.test', 'Ana', 'Anić'),
                    (2, 'commenter@example.test', 'Iva', 'Ivić')""",
                """INSERT INTO role_requests VALUES
                    (10, 1, 'rejected', 'Nedostaje podatak'),
                    (11, 1, 'pending', NULL),
                    (12, 3, 'approved', NULL)""",
                "INSERT INTO locations VALUES (20, 1, 'Jezero'), (21, NULL, 'Reka')",
                """INSERT INTO comments VALUES
                    (30, 20, 2, 'Naslov', 'Tekst komentara'),
                    (31, 21, 2, 'Naslov', 'Tekst komentara'),
                    (32, 20, NULL, 'Naslov', 'Tekst komentara')""",
            ):
                connection.exec_driver_sql(statement)
        yield database
    finally:
        try:
            if created_tables:
                with engine.begin() as connection:
                    for table in reversed(created_tables):
                        connection.exec_driver_sql(f"DROP TABLE {table}")
        finally:
            engine.dispose()


@pytest.fixture
def email_session(email_database):
    with email_database.sessions() as session:
        yield session


def test_role_decision_uses_requester_and_skips_pending_or_missing_rows(email_session):
    kind = EmailKind.ROLE_DECISION
    email = read_email_notification(email_session, kind, 10)

    assert email is not None
    assert email.recipient == "author@example.test"
    assert "Nedostaje podatak" in email.text
    for missing_id in (11, 12, 99):
        assert read_email_notification(email_session, kind, missing_id) is None


def test_comment_uses_location_author_and_supports_anonymized_comments(email_session):
    kind = EmailKind.LOCATION_COMMENT
    email = read_email_notification(email_session, kind, 30)
    anonymous = read_email_notification(email_session, kind, 32)

    assert email is not None
    assert email.recipient == "author@example.test"
    assert "Iva Ivić" in email.text
    assert anonymous is not None
    assert "Anonimni korisnik" in anonymous.text
    for missing_id in (31, 99):
        assert read_email_notification(email_session, kind, missing_id) is None


class SmtpHandler(StreamRequestHandler):
    timeout = 5

    def handle(self):
        self.wfile.write(b"220 localhost test SMTP\r\n")
        authenticated = False
        recipient = b""
        while line := self.rfile.readline():
            command, _, argument = line.rstrip(b"\r\n").partition(b" ")
            command = command.upper()
            if command == b"EHLO":
                self.wfile.write(b"250-localhost\r\n250 AUTH PLAIN\r\n")
            elif command == b"AUTH":
                expected = base64.b64encode(b"\0sender@example.test\0test-password")
                authenticated = argument == b"PLAIN " + expected
                self.wfile.write(
                    b"235 OK\r\n" if authenticated else b"535 Invalid login\r\n"
                )
            elif not authenticated:
                self.wfile.write(b"530 Login required\r\n")
            elif command in (b"MAIL", b"RSET"):
                self.wfile.write(b"250 OK\r\n")
            elif command == b"RCPT":
                recipient = argument.partition(b":")[2].strip(b"<>")
                if recipient == b"commenter@example.test":
                    self.server.rejections.put(recipient)
                    self.wfile.write(b"550 Recipient rejected\r\n")
                else:
                    self.wfile.write(b"250 Accepted\r\n")
            elif command == b"DATA":
                self.wfile.write(b"354 End with a dot\r\n")
                data = bytearray()
                while (line := self.rfile.readline()) and line != b".\r\n":
                    data.extend(line[1:] if line.startswith(b"..") else line)
                if not line:
                    return
                self.server.deliveries.put((recipient, bytes(data)))
                self.wfile.write(b"250 Stored\r\n")
            elif command == b"QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            else:
                self.wfile.write(b"500 Unsupported command\r\n")


class SmtpTestServer(TCPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), SmtpHandler)
        self.deliveries = Queue()
        self.rejections = Queue()


@pytest.fixture
def smtp_server(tmp_path):
    cert = tmp_path / "smtp.crt"
    key = tmp_path / "smtp.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    with SmtpTestServer() as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.env = {
            "SSL_CERT_FILE": str(cert),
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(server.server_address[1]),
            "SMTP_SECURITY": "ssl",
            "SMTP_USERNAME": "sender@example.test",
            "SMTP_PASSWORD": "test-password",
            "SMTP_FROM": "sender@example.test",
            "DEMO_SEED_ENABLED": "false",
        }
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_standard_dispatcher_delivers_email_and_reports_smtp_rejection(
    rq_redis, email_database, smtp_server, tmp_path
):
    queue = RqJobQueue(rq_redis, settings=JobSettings())
    job_ids = []
    log_path = tmp_path / "email-dispatcher.log"
    env = dict(
        os.environ,
        APP_ENV="test",
        LOG_LEVEL="INFO",
        **smtp_server.env,
    )
    try:
        with (
            log_path.open("w") as output,
            subprocess.Popen(
                [sys.executable, "-m", "backend.worker"],
                cwd=Path(__file__).resolve().parents[3],
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            ) as dispatcher,
        ):
            try:
                for kind, resource_id in (
                    (EmailKind.ROLE_DECISION, 10),
                    (EmailKind.LOCATION_COMMENT, 30),
                    (EmailKind.ROLE_DECISION, 13),
                ):
                    with SqlAlchemyUnitOfWork(email_database.sessions) as uow:
                        if resource_id == 13:
                            uow.session.execute(
                                text(
                                    "INSERT INTO role_requests VALUES (13, 2, 'approved', NULL)"
                                )
                            )
                        uow.commit()
                    job_id = enqueue_email(queue, kind, resource_id)
                    assert job_id is not None
                    job_ids.append(job_id)

                expected = [JobState.FINISHED, JobState.FINISHED, JobState.FAILED]
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    assert dispatcher.poll() is None, log_path.read_text()
                    statuses = [queue.status(job_id) for job_id in job_ids]
                    if all(
                        state in (JobState.FINISHED, JobState.FAILED)
                        for state in statuses
                    ):
                        break
                    time.sleep(0.05)
                logs = log_path.read_text()
                assert [queue.status(job_id) for job_id in job_ids] == expected, logs

                received = {}
                for job_id in job_ids[:2]:
                    job = Job.fetch(
                        job_id, connection=rq_redis, serializer=JSONSerializer
                    )
                    child_pid = job.return_value()["child_pid"]
                    assert len({os.getpid(), dispatcher.pid, child_pid}) == 3
                    assert f"Email job {job_id} child_pid={child_pid}" in logs
                    recipient, raw_message = smtp_server.deliveries.get_nowait()
                    assert recipient == b"author@example.test"
                    message = BytesParser(policy=policy.default).parsebytes(raw_message)
                    received[str(message["Subject"])] = message.get_body().get_content()

                assert (
                    "Nedostaje podatak" in received["Zahtev za ulogu autora je odbijen"]
                )
                comment = received["Novi komentar na vašoj lokaciji"]
                assert all(
                    value in comment
                    for value in ("Iva Ivić", "Jezero", "Tekst komentara")
                )
                assert smtp_server.deliveries.empty()
                assert smtp_server.rejections.get_nowait() == b"commenter@example.test"
                assert f"Job {job_ids[2]} child failed (MailDeliveryError)" in logs
            finally:
                if dispatcher.poll() is None:
                    dispatcher.terminate()
                    try:
                        dispatcher.wait(timeout=22)
                    except subprocess.TimeoutExpired:
                        os.killpg(dispatcher.pid, signal.SIGKILL)
                        dispatcher.wait(timeout=2)
    finally:
        email_queue = rq_queue(QueueName.EMAILS, rq_redis)
        for job_id in job_ids:
            email_queue.remove(job_id)
            try:
                Job.fetch(
                    job_id, connection=rq_redis, serializer=JSONSerializer
                ).delete()
            except NoSuchJobError:
                pass
            rq_redis.delete(Result.get_key(job_id))
