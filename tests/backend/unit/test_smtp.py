import os
import smtplib
import unittest
from unittest.mock import ANY, call, patch

from backend.bootstrap.email_jobs import build_mail_sender
from backend.infra.notifications.smtp import MailDeliveryError, SmtpMailSender


SMTP_USERNAME = "sender@example.test"
SMTP_PASSWORD = "example-app-password"
RECIPIENT = "recipient@example.test"
DEMO_MAIL = {
    "APP_ENV": "demo",
    "DEMO_SEED_ENABLED": "true",
    "DEMO_EMAIL_INBOX": "showcase@example.test",
}


@patch("backend.infra.notifications.smtp.smtplib.SMTP")
class SmtpMailSenderTests(unittest.TestCase):
    def setUp(self):
        smtp_env = patch.dict(
            os.environ,
            {
                "SMTP_HOST": "smtp.gmail.com",
                "SMTP_PORT": "587",
                "SMTP_SECURITY": "starttls",
                "SMTP_USERNAME": SMTP_USERNAME,
                "SMTP_PASSWORD": SMTP_PASSWORD,
                "SMTP_FROM": "",
            },
            clear=True,
        )
        smtp_env.start()
        self.addCleanup(smtp_env.stop)

    def test_explicit_adapter_inputs_ignore_deployment_settings(self, smtp):
        with patch.dict(
            os.environ, {"APP_ENV": "production", "SMTP_TIMEOUT": "invalid"}
        ):
            sender = SmtpMailSender(
                host="smtp.example.test",
                port=587,
                security="starttls",
                username=SMTP_USERNAME,
                password=SMTP_PASSWORD,
                sender=SMTP_USERNAME,
                timeout=3,
                delivery_inbox="test@example.test",
            )
            sender.send(RECIPIENT, "Test", "Test message")

        smtp.assert_called_once_with("smtp.example.test", 587, timeout=3)
        smtp.return_value.send_message.assert_called_once_with(
            ANY, from_addr=SMTP_USERNAME, to_addrs=["test@example.test"]
        )

    def test_starts_tls_before_login_and_sends_from_gmail_account(self, smtp):
        sender = build_mail_sender()

        sender.send(RECIPIENT, "Role request approved", "Your request was approved.")

        smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=5)
        connection = smtp.return_value
        self.assertEqual(
            connection.method_calls,
            [
                call.starttls(context=ANY),
                call.login(SMTP_USERNAME, SMTP_PASSWORD),
                call.send_message(ANY, from_addr=SMTP_USERNAME, to_addrs=[RECIPIENT]),
            ],
        )
        message = connection.send_message.call_args.args[0]
        self.assertEqual(message["From"], SMTP_USERNAME)
        self.assertEqual(message["To"], RECIPIENT)
        self.assertEqual(message["Subject"], "Role request approved")
        self.assertEqual(message.get_content(), "Your request was approved.\n")

    def test_demo_redirect_changes_only_the_envelope_recipient(self, smtp):
        recipient = "author1@demo.example.test"
        with patch.dict(os.environ, DEMO_MAIL):
            build_mail_sender().send(recipient, "New comment", "Comment text")

        delivery = smtp.return_value.send_message.call_args
        self.assertEqual(
            delivery.kwargs,
            {
                "from_addr": SMTP_USERNAME,
                "to_addrs": [DEMO_MAIL["DEMO_EMAIL_INBOX"]],
            },
        )
        message = delivery.args[0]
        self.assertEqual(message["From"], SMTP_USERNAME)
        self.assertEqual(message["To"], recipient)
        self.assertEqual(message["Subject"], "New comment")
        self.assertEqual(message.get_content(), "Comment text\n")

    def test_demo_redirect_includes_regular_and_alias_addresses(self, smtp):
        with patch.dict(os.environ, DEMO_MAIL):
            sender = build_mail_sender()
            for recipient in (RECIPIENT, "author1+personal@example.test"):
                sender.send(recipient, "Test", "Test message")
                self.assertEqual(
                    smtp.return_value.send_message.call_args.kwargs["to_addrs"],
                    [DEMO_MAIL["DEMO_EMAIL_INBOX"]],
                )

    def test_demo_redirect_is_off_in_production_or_without_opt_in(self, smtp):
        recipient = "author1@demo.example.test"
        for override in (
            {"APP_ENV": "production"},
            {"DEMO_SEED_ENABLED": "false"},
            {"DEMO_EMAIL_INBOX": ""},
        ):
            with (
                self.subTest(override=override),
                patch.dict(os.environ, {**DEMO_MAIL, **override}),
            ):
                build_mail_sender().send(recipient, "Test", "Test message")
                self.assertEqual(
                    smtp.return_value.send_message.call_args.kwargs["to_addrs"],
                    [recipient],
                )

    def test_reports_authentication_failure_without_server_response_text(self, smtp):
        connection = smtp.return_value
        connection.login.side_effect = smtplib.SMTPAuthenticationError(
            535, b"Example provider diagnostic"
        )

        with self.assertRaisesRegex(
            MailDeliveryError, r"^SMTP did not accept the message \(status 535\)\.$"
        ):
            build_mail_sender().send(RECIPIENT, "Test", "Test message")

        connection.send_message.assert_not_called()

    def test_keeps_delivery_success_when_disconnect_follows_acceptance(self, smtp):
        connection = smtp.return_value
        connection.__exit__.side_effect = smtplib.SMTPServerDisconnected(
            "Connection closed after message acceptance"
        )

        build_mail_sender().send(RECIPIENT, "Test", "Test message")

        connection.send_message.assert_called_once()

    def test_rejects_unencrypted_smtp(self, smtp):
        with patch.dict(os.environ, {"SMTP_SECURITY": "plain"}):
            with self.assertRaisesRegex(ValueError, "starttls or ssl"):
                build_mail_sender()
        smtp.assert_not_called()
