"""Private profile images stored as one image per user."""

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from backend.infra.persistence.models.base import Base


class UserImage(Base):
    __tablename__ = "user_images"
    __table_args__ = (
        CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_user_images_mime_type",
        ),
        CheckConstraint(
            "size_bytes BETWEEN 1 AND 5242880",
            name="ck_user_images_size_bytes",
        ),
        CheckConstraint(
            "width BETWEEN 1 AND 4096",
            name="ck_user_images_width",
        ),
        CheckConstraint(
            "height BETWEEN 1 AND 4096",
            name="ck_user_images_height",
        ),
        {"mysql_charset": "utf8mb4"},
    )

    owner_id: Mapped[int] = mapped_column(
        mysql.BIGINT(unsigned=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    content: Mapped[bytes] = mapped_column(mysql.MEDIUMBLOB, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(
        mysql.INTEGER(unsigned=True), nullable=False
    )
    width: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
    height: Mapped[int] = mapped_column(mysql.INTEGER(unsigned=True), nullable=False)
