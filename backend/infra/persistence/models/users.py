"""Persistent user identity and private profile data."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.mysql import BIGINT, INTEGER
from sqlalchemy.orm import Mapped, mapped_column, validates

from backend.domain.users import UserRole, normalize_email
from backend.infra.persistence.models.base import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint("role IN ('fisher', 'author', 'admin')", name="ck_users_role"),
        CheckConstraint("auth_version >= 1", name="ck_users_auth_version"),
        Index("ix_users_role", "role"),
        {"mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), primary_key=True, autoincrement=True
    )
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(512))
    auth_version: Mapped[int] = mapped_column(
        INTEGER(unsigned=True), default=1, server_default="1"
    )
    birth_date: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(32))
    country: Mapped[str] = mapped_column(String(100))
    street: Mapped[str] = mapped_column(String(150))
    street_number: Mapped[str] = mapped_column(String(20))
    role: Mapped[str] = mapped_column(
        String(16), default=UserRole.FISHER.value, server_default=UserRole.FISHER.value
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @validates("email")
    def normalize_identity_email(self, _key: str, value: str) -> str:
        return normalize_email(value)
