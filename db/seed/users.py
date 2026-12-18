"""Idempotent initial administrator; the caller owns the SQL transaction."""

from dataclasses import dataclass, field
from datetime import date
from typing import Mapping

from marshmallow import ValidationError
from marshmallow.validate import Email
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session

from backend.domain.users import UserRole, normalize_email
from backend.infra.persistence.models import User
from backend.infra.security.passwords import hash_password


@dataclass(frozen=True, repr=False)
class AdminCredentials:
    email: str = field(repr=False)
    password: str = field(repr=False)

    def __post_init__(self) -> None:
        try:
            normalized = normalize_email(self.email)
            if len(normalized) > 254:
                raise ValueError
            Email()(normalized)
        except (TypeError, ValueError, ValidationError):
            raise ValueError("Set ADMIN_EMAIL to a valid email address.") from None
        if not isinstance(self.password, str) or not self.password:
            raise ValueError("Set ADMIN_PASSWORD before seeding the administrator.")
        object.__setattr__(self, "email", normalized)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "AdminCredentials":
        return cls(env.get("ADMIN_EMAIL", ""), env.get("ADMIN_PASSWORD", ""))


def seed_admin(session: Session, credentials: AdminCredentials) -> User:
    # A no-op upsert handles concurrent seeds without replacing a password or role.
    statement = insert(User).values(
        first_name="System",
        last_name="Administrator",
        email=credentials.email,
        password_hash=hash_password(credentials.password),
        auth_version=1,
        birth_date=date(1970, 1, 1),
        gender="unspecified",
        country="N/A",
        street="N/A",
        street_number="N/A",
        role=UserRole.ADMIN.value,
    )
    session.execute(statement.on_duplicate_key_update(id=User.id))
    user = session.scalar(
        select(User)
        .where(User.email == credentials.email)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or user.role != UserRole.ADMIN.value:
        raise ValueError("ADMIN_EMAIL is already assigned to a non-administrator.")
    return user
