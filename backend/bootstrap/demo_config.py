"""Environment settings shared by the demo seed and SMTP envelope routing."""

import os

from marshmallow import ValidationError
from marshmallow.validate import Email

from backend.domain.users import normalize_email


DEMO_ACCOUNT_KEYS = ("author1", "author2", "author3", "fisher1", "fisher2")
DEMO_ENVIRONMENTS = {"development", "test", "demo"}


def _email_setting(name: str) -> str:
    try:
        email = os.environ.get(name, "").strip()
        if len(email) > 254:
            raise ValueError
        Email()(email)
        return email
    except (ValueError, ValidationError):
        raise ValueError(f"Set {name} to a valid email address.") from None


def demo_account_emails() -> dict[str, str]:
    emails = {
        key: normalize_email(_email_setting(f"DEMO_{key.upper()}_EMAIL"))
        for key in DEMO_ACCOUNT_KEYS
    }
    if len(set(emails.values())) != len(emails):
        raise ValueError("Demo account emails must be distinct.")
    return emails


def demo_account_passwords() -> dict[str, str]:
    passwords = {}
    for key in DEMO_ACCOUNT_KEYS:
        name = f"DEMO_{key.upper()}_PASSWORD"
        password = os.environ.get(name, "")
        if not password.strip() or not 8 <= len(password) <= 128:
            raise ValueError(f"Set {name} to a password between 8 and 128 characters.")
        passwords[key] = password
    return passwords


def demo_mail_destinations() -> dict[str, str]:
    if (
        os.environ.get("APP_ENV") not in DEMO_ENVIRONMENTS
        or os.environ.get("DEMO_SEED_ENABLED", "").strip().lower() != "true"
        or not os.environ.get("DEMO_EMAIL_INBOX", "").strip()
    ):
        return {}
    inbox = _email_setting("DEMO_EMAIL_INBOX")
    return dict.fromkeys(demo_account_emails().values(), inbox)
