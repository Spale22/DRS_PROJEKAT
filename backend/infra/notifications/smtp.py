import math
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Mapping, Optional

from backend.bootstrap.config import SmtpSettings
from backend.bootstrap.demo_config import demo_mail_destinations
from backend.services.mail import MailSender


class MailDeliveryError(RuntimeError):
    """SMTP did not confirm that it accepted the message."""


class SmtpMailSender(MailSender):
    def __init__(
        self,
        *,
        host: str,
        port: int,
        security: str,
        username: str,
        password: str,
        sender: str,
        timeout: float = SmtpSettings.timeout,
        delivery_destinations: Optional[Mapping[str, str]] = None,
    ) -> None:
        if not all((host, sender)) or not 1 <= port <= 65535:
            raise ValueError("Configure a valid SMTP endpoint and sender.")
        if security not in ("starttls", "ssl", "mailpit"):
            raise ValueError("SMTP_SECURITY must be starttls, ssl or mailpit.")
        if security == "mailpit":
            if os.environ.get("APP_ENV") not in ("development", "test"):
                raise ValueError("Mailpit is available in development and test only.")
            if username or password:
                raise ValueError("Clear SMTP credentials when using Mailpit.")
        elif not username or not password:
            raise ValueError("Configure SMTP credentials.")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("SMTP_TIMEOUT must be a positive number of seconds.")
        self._timeout = timeout
        self._host = host
        self._port = port
        self._security = security
        self._username = username
        self._password = password
        self._sender = sender
        self._delivery_destinations = dict(delivery_destinations or {})

    @classmethod
    def from_env(cls) -> "SmtpMailSender":
        settings = SmtpSettings.from_env()
        return cls(
            host=settings.host,
            port=settings.port,
            security=settings.security,
            username=settings.username,
            password=settings.password,
            sender=settings.sender,
            timeout=settings.timeout,
            delivery_destinations=demo_mail_destinations(),
        )

    def send(self, recipient: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(text)
        destination = self._delivery_destinations.get(recipient.strip().lower(), recipient)

        tls_context = ssl.create_default_context()
        accepted = False
        try:
            if self._security == "ssl":
                smtp = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=self._timeout, context=tls_context
                )
            else:
                smtp = smtplib.SMTP(self._host, self._port, timeout=self._timeout)

            with smtp:
                if self._security == "starttls":
                    smtp.starttls(context=tls_context)
                if self._security != "mailpit":
                    smtp.login(self._username, self._password)
                smtp.send_message(message, from_addr=self._sender, to_addrs=[destination])
                accepted = True
        except smtplib.SMTPResponseException as error:
            if not accepted:
                raise MailDeliveryError(
                    f"SMTP did not accept the message (status {error.smtp_code})."
                ) from None
        except OSError:
            # A failed QUIT does not undo an accepted message.
            if not accepted:
                raise MailDeliveryError(
                    "SMTP did not confirm message acceptance."
                ) from None
