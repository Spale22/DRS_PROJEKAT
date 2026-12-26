"""Add images for fishing locations and their comments.

Revision ID: location_media
Revises: catch_models
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "location_media"
down_revision = "catch_models"
branch_labels = None
depends_on = None


def _create_image_table(
    table_name: str, owner_table: str, constraint_prefix: str
) -> None:
    op.create_table(
        table_name,
        sa.Column("owner_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("content", mysql.MEDIUMBLOB(), nullable=False),
        sa.Column("mime_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("width", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            [f"{owner_table}.id"],
            name=f"fk_{constraint_prefix}_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("owner_id"),
        sa.CheckConstraint(
            "mime_type IN ('image/jpeg', 'image/png', 'image/webp')",
            name=f"ck_{constraint_prefix}_mime_type",
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 5242880",
            name=f"ck_{constraint_prefix}_size_bytes",
        ),
        sa.CheckConstraint(
            "width BETWEEN 1 AND 4096",
            name=f"ck_{constraint_prefix}_width",
        ),
        sa.CheckConstraint(
            "height BETWEEN 1 AND 4096",
            name=f"ck_{constraint_prefix}_height",
        ),
        mysql_charset="utf8mb4",
    )


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table_name in ("locations", "comments"):
        if not inspector.has_table(table_name):
            raise RuntimeError(f"Missing prerequisite table: {table_name}.")
    for table_name in ("location_images", "comment_images"):
        if inspector.has_table(table_name):
            raise RuntimeError(f"Unexpected existing table: {table_name}.")

    _create_image_table("location_images", "locations", "location_images")
    _create_image_table("comment_images", "comments", "comment_images")


def downgrade() -> None:
    op.drop_table("comment_images")
    op.drop_table("location_images")
