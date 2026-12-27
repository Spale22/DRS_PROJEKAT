"""Shared opt-in for demo seeding and SMTP envelope routing."""

import os

from marshmallow import ValidationError
from marshmallow.validate import Email


DEMO_ENVIRONMENTS = {"development", "test", "demo"}


def demo_enabled() -> bool:
    flag = os.environ.get("DEMO_SEED_ENABLED", "false").strip().lower()
    if flag not in {"true", "false"}:
        raise ValueError("DEMO_SEED_ENABLED must be true or false.")
    if flag == "true" and os.environ.get("APP_ENV") not in DEMO_ENVIRONMENTS:
        raise ValueError("Demo seeding requires APP_ENV=development, test or demo.")
    return flag == "true"


def demo_account_passwords() -> dict[str, str]:
    passwords = {}
    for role in ("author", "fisher"):
        name = f"{role.upper()}_DEMO_PSWD"
        password = os.environ.get(name, "")
        if not password.strip() or not 8 <= len(password) <= 128:
            raise ValueError(f"Set {name} to a password between 8 and 128 characters.")
        passwords[role] = password
    return passwords


def demo_inbox() -> str | None:
    if os.environ.get("APP_ENV") not in DEMO_ENVIRONMENTS or not demo_enabled():
        return None
    inbox = os.environ.get("DEMO_EMAIL_INBOX", "").strip()
    if not inbox:
        return None
    try:
        if len(inbox) > 254:
            raise ValueError
        Email()(inbox)
    except (ValueError, ValidationError):
        raise ValueError("Set DEMO_EMAIL_INBOX to a valid email address.") from None
    return inbox
