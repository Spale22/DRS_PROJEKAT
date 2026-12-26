from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class FishSpecies(Base):
    __tablename__ = "fish_species"

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    locations: Mapped[list["Location"]] = relationship(
        secondary="location_target_species",
        back_populates="target_species",
    )


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    locations: Mapped[list["Location"]] = relationship(
        secondary="location_tags",
        back_populates="tags",
    )


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_locations_latitude"),
        CheckConstraint(
            "longitude BETWEEN -180 AND 180", name="ck_locations_longitude"
        ),
        CheckConstraint("duration_minutes > 0", name="ck_locations_duration"),
        CheckConstraint(
            "recommended_fisher_count > 0",
            name="ck_locations_fisher_count",
        ),
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_locations_difficulty",
        ),
        Index("ix_locations_author_id", "author_id"),
        Index("ix_locations_water_type", "water_type"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True)
    author_id: Mapped[Optional[int]] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(150))
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    water_type: Mapped[str] = mapped_column(String(50))
    recommended_season: Mapped[str] = mapped_column(String(100))
    recommended_time_of_day: Mapped[str] = mapped_column(String(100))
    duration_minutes: Mapped[int]
    difficulty: Mapped[str] = mapped_column(String(20))
    recommended_fisher_count: Mapped[int]
    equipment_bait: Mapped[str] = mapped_column(Text)
    technique_steps: Mapped[str] = mapped_column(Text)
    weather_revision: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    target_species: Mapped[list["FishSpecies"]] = relationship(
        secondary="location_target_species",
        back_populates="locations",
    )
    tags: Mapped[list["Tag"]] = relationship(
        secondary="location_tags",
        back_populates="locations",
    )


class LocationTargetSpecies(Base):
    __tablename__ = "location_target_species"

    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    species_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("fish_species.id", ondelete="RESTRICT"),
        primary_key=True,
    )


class LocationTag(Base):
    __tablename__ = "location_tags"

    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("tags.id", ondelete="RESTRICT"),
        primary_key=True,
    )


class Rating(Base):
    __tablename__ = "ratings"
    __table_args__ = (
        CheckConstraint("value BETWEEN 1 AND 5", name="ck_ratings_value"),
        Index("ix_ratings_location_id", "location_id"),
    )

    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    value: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (Index("ix_favorites_location_id", "location_id"),)

    user_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Follow(Base):
    __tablename__ = "follows"
    __table_args__ = (Index("ix_follows_location_id", "location_id"),)

    user_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint("CHAR_LENGTH(title) <= 150", name="ck_comments_title"),
        CheckConstraint("CHAR_LENGTH(body) <= 5000", name="ck_comments_body"),
        Index("ix_comments_location_created_id", "location_id", "created_at", "id"),
        Index("ix_comments_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(mysql.BIGINT(unsigned=True), primary_key=True)
    location_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(150))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


# Import model modules here as they are added so Alembic sees the complete metadata.
from backend.infra.persistence.models.users import User as User
from backend.infra.persistence.models.author_requests import RoleRequest as RoleRequest
from backend.infra.persistence.models.user_images import UserImage as UserImage
from backend.infra.persistence.models.catches import (
    Catch as Catch,
    CatchImage as CatchImage,
)
from backend.infra.persistence.models.location_media import (
    CommentImage as CommentImage,
    LocationImage as LocationImage,
)
