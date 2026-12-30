"""Persistent catch records and their optional dependent images."""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.mysql import BIGINT, INTEGER, MEDIUMBLOB
from sqlalchemy.orm import Mapped, mapped_column

from backend.infra.persistence.models.base import Base


class Catch(Base):
    __tablename__ = "catches"
    __table_args__ = (
        CheckConstraint("weight_kg > 0", name="ck_catches_weight"),
        CheckConstraint("length_cm > 0", name="ck_catches_length"),
        Index("ix_catches_location_weight_id", "location_id", "weight_kg", "id"),
        Index("ix_catches_user_caught_on", "user_id", "caught_on"),
        Index("ix_catches_species_id", "species_id"),
        {"mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), primary_key=True, autoincrement=True
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey("users.id", name="fk_catches_user", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey("locations.id", name="fk_catches_location", ondelete="CASCADE"),
    )
    species_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey("fish_species.id", name="fk_catches_species", ondelete="RESTRICT"),
    )
    weight_kg: Mapped[Decimal] = mapped_column(Numeric(8, 3))
    length_cm: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    caught_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CatchImage(Base):
    __tablename__ = "catch_images"
    __table_args__ = (
        CheckConstraint(
            "size_bytes BETWEEN 1 AND 5242880", name="ck_catch_images_size"
        ),
        CheckConstraint("width > 0 AND height > 0", name="ck_catch_images_dimensions"),
        {"mysql_charset": "utf8mb4"},
    )

    owner_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        ForeignKey("catches.id", name="fk_catch_images_owner", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    content: Mapped[bytes] = mapped_column(MEDIUMBLOB(), deferred=True)
    mime_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(INTEGER(unsigned=False))
    width: Mapped[int] = mapped_column(INTEGER(unsigned=False))
    height: Mapped[int] = mapped_column(INTEGER(unsigned=False))
