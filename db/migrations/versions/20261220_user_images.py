"""Create persistent user profile images.

Revision ID: user_images
Revises: author_requests
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "user_images"
down_revision = "author_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_images",
        sa.Column(
            "owner_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
        ),
        sa.Column("content", mysql.MEDIUMBLOB(), nullable=False),
        sa.Column("mime_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name="fk_user_images_owner_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("owner_id"),
        sa.CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name="ck_user_images_mime_type",
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 5242880",
            name="ck_user_images_size_bytes",
        ),
        sa.CheckConstraint(
            "width BETWEEN 1 AND 4096",
            name="ck_user_images_width",
        ),
        sa.CheckConstraint(
            "height BETWEEN 1 AND 4096",
            name="ck_user_images_height",
        ),
        mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("user_images")
