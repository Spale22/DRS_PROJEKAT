import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from backend.bootstrap.email_jobs import run_email_job
from backend.infra.notifications.smtp import MailDeliveryError
from backend.services.email_queue import commit_and_enqueue_email
from backend.services.job_queue import QueueFull, QueueName
from backend.services.mail import EmailKind, location_comment_email, role_decision_email
from backend.worker.runner import _run_target


RECIPIENT = "recipient@example.test"


class EmailQueueTests(unittest.TestCase):
    def test_commit_precedes_enqueue_and_payload_only_identifies_resource(self):
        dependencies = Mock()

        job_id = commit_and_enqueue_email(
            dependencies.uow, dependencies.queue, EmailKind.ROLE_DECISION, 42
        )

        self.assertIs(job_id, dependencies.queue.enqueue.return_value)
        self.assertEqual(
            dependencies.mock_calls,
            [
                call.uow.commit(),
                call.queue.enqueue(QueueName.EMAILS, "role_decision", 42),
            ],
        )

    def test_commit_failure_prevents_enqueue(self):
        uow, queue = Mock(), Mock()
        uow.commit.side_effect = RuntimeError("Commit failed.")

        with self.assertRaisesRegex(RuntimeError, "Commit failed"):
            commit_and_enqueue_email(uow, queue, EmailKind.LOCATION_COMMENT, 42)

        queue.enqueue.assert_not_called()

    def test_queue_failure_after_commit_returns_warning_signal(self):
        uow, queue = Mock(), Mock()
        queue.enqueue.side_effect = QueueFull()

        with self.assertLogs("backend.services.email_queue", "WARNING"):
            result = commit_and_enqueue_email(
                uow, queue, EmailKind.LOCATION_COMMENT, 42
            )

        self.assertIsNone(result)
        uow.commit.assert_called_once_with()
        uow.rollback.assert_not_called()


class EmailMessageTests(unittest.TestCase):
    def test_approval_and_rejection_include_the_decision(self):
        approved = role_decision_email(RECIPIENT, "approved", None)
        rejected = role_decision_email(RECIPIENT, "rejected", "Nedovoljno podataka")

        self.assertIn("odobren", approved.subject)
        self.assertIn("odbijen", rejected.subject)
        self.assertIn("Nedovoljno podataka", rejected.text)
        self.assertEqual(
            (approved.recipient, rejected.recipient), (RECIPIENT, RECIPIENT)
        )

    def test_comment_includes_location_commenter_title_and_text(self):
        notification = location_comment_email(
            RECIPIENT, "Jezero", "Mika Mikić", "Uspešan dan", "Ulov na plovak."
        )

        self.assertEqual(notification.recipient, RECIPIENT)
        for value in ("Jezero", "Mika Mikić", "Uspešan dan", "Ulov na plovak."):
            self.assertIn(value, notification.text)


@patch("backend.bootstrap.email_jobs.build_mail_sender")
@patch("backend.bootstrap.email_jobs.read_email_notification")
class EmailJobTests(unittest.TestCase):
    def test_sends_after_releasing_the_database_session(self, read_notification, smtp):
        session_context = MagicMock()
        resources = SimpleNamespace(
            job_id="email-job",
            database=Mock(sessions=Mock(return_value=session_context)),
        )
        read_notification.return_value = location_comment_email(
            RECIPIENT, "Jezero", None, "Naslov", "Tekst."
        )

        def confirm_session_closed(*_args):
            session_context.__exit__.assert_called_once()

        smtp.return_value.send.side_effect = confirm_session_closed

        with self.assertLogs("backend.bootstrap.email_jobs", "INFO") as logs:
            run_email_job(resources, "location_comment", 42)

        smtp.return_value.send.assert_called_once()
        self.assertIn("outcome=smtp_accepted", logs.output[0])

    def test_skips_smtp_for_missing_resource_or_recipient(
        self, read_notification, smtp
    ):
        resources = SimpleNamespace(job_id="email-job", database=Mock())
        resources.database.sessions.return_value = nullcontext(Mock())
        read_notification.return_value = None

        with self.assertLogs("backend.bootstrap.email_jobs", "INFO") as logs:
            run_email_job(resources, "location_comment", 42)

        smtp.assert_not_called()
        self.assertIn("outcome=skipped", logs.output[0])

    def test_smtp_failure_is_reported_to_the_dispatcher(self, read_notification, smtp):
        session = Mock()
        resources = SimpleNamespace(job_id="email-job", database=Mock())
        resources.database.sessions.return_value = nullcontext(session)
        read_notification.return_value = role_decision_email(
            RECIPIENT, "approved", None
        )
        smtp.return_value.send.side_effect = MailDeliveryError("Private SMTP details.")
        result = MagicMock()

        with (
            self.assertLogs("backend.worker.runner", "ERROR") as logs,
            self.assertRaises(SystemExit) as failed,
        ):
            _run_target(
                result,
                lambda _id: run_email_job(resources, "role_decision", 42),
                "email-job",
                (),
            )

        read_notification.assert_called_once_with(session, EmailKind.ROLE_DECISION, 42)
        self.assertEqual(failed.exception.code, 1)
        result.send_bytes.assert_called_once_with(b"0")
        self.assertIn("MailDeliveryError", logs.output[0])
        self.assertNotIn("Private SMTP details", logs.output[0])
