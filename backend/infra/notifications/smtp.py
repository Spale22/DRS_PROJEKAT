import os
import smtplib
import ssl
from email.message import EmailMessage


class MailDeliveryError(RuntimeError):
    """SMTP did not confirm that it accepted the message."""


class SmtpMailSender:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        security: str,
        username: str,
        password: str,
        sender: str,
    ) -> None:
        if not all((host, username, password, sender)) or not 1 <= port <= 65535:
            raise ValueError("Configure a valid SMTP endpoint, credentials and sender.")
        if security not in ("starttls", "ssl"):
            raise ValueError("SMTP_SECURITY must be starttls or ssl.")
        self._host = host
        self._port = port
        self._security = security
        self._username = username
        self._password = password
        self._sender = sender

    @classmethod
    def from_env(cls) -> "SmtpMailSender":
        username = os.environ.get("SMTP_USERNAME", "")
        return cls(
            host=os.environ.get("SMTP_HOST", "smtp.gmail.com"),
            port=int(os.environ.get("SMTP_PORT", "587")),
            security=os.environ.get("SMTP_SECURITY", "starttls"),
            username=username,
            password=os.environ.get("SMTP_PASSWORD", ""),
            sender=os.environ.get("SMTP_FROM") or username,
        )

    def send(self, recipient: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(text)

        tls_context = ssl.create_default_context()
        accepted = False
        try:
            if self._security == "ssl":
                smtp = smtplib.SMTP_SSL(
                    self._host, self._port, timeout=5, context=tls_context
                )
            else:
                smtp = smtplib.SMTP(self._host, self._port, timeout=5)

            with smtp:
                if self._security == "starttls":
                    smtp.starttls(context=tls_context)
                smtp.login(self._username, self._password)
                smtp.send_message(message, from_addr=self._sender, to_addrs=[recipient])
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
