from dataclasses import dataclass
from enum import Enum
from typing import Optional, Protocol


class MailSender(Protocol):
    def send(self, recipient: str, subject: str, text: str) -> None: ...


class EmailKind(str, Enum):
    ROLE_DECISION = "role_decision"
    LOCATION_COMMENT = "location_comment"


@dataclass(frozen=True)
class EmailNotification:
    recipient: str
    subject: str
    text: str

    def send(self, sender: MailSender) -> None:
        sender.send(self.recipient, self.subject, self.text)


def role_decision_email(
    recipient: str, status: str, rejection_reason: Optional[str]
) -> EmailNotification:
    if status == "approved":
        return EmailNotification(
            recipient,
            "Zahtev za ulogu autora je odobren",
            "Vaš zahtev za ulogu autora je odobren.",
        )
    if status == "rejected" and rejection_reason:
        return EmailNotification(
            recipient,
            "Zahtev za ulogu autora je odbijen",
            f"Vaš zahtev za ulogu autora je odbijen.\n\nRazlog: {rejection_reason}",
        )
    raise ValueError("Role decision is incomplete.")


def location_comment_email(
    recipient: str, location: str, commenter: Optional[str], title: str, body: str
) -> EmailNotification:
    return EmailNotification(
        recipient,
        "Novi komentar na vašoj lokaciji",
        f"Lokacija: {location}\nAutor komentara: {commenter or 'Anonimni korisnik'}"
        f"\n\n{title}\n{body}",
    )
