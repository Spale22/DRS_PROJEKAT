"""Add user identities and private profiles.

Revision ID: user_identities
Revises: b01_location_models
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "user_identities"
down_revision = "b01_location_models"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
        ),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column(
            "auth_version",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            server_default="1",
        ),
        sa.Column("birth_date", sa.Date(), nullable=False),
        sa.Column("gender", sa.String(32), nullable=False),
        sa.Column("country", sa.String(100), nullable=False),
        sa.Column("street", sa.String(150), nullable=False),
        sa.Column("street_number", sa.String(20), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="fisher"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint(
            "role IN ('fisher', 'author', 'admin')", name="ck_users_role"
        ),
        sa.CheckConstraint("auth_version >= 1", name="ck_users_auth_version"),
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_users_role", "users", ["role"])


def downgrade() -> None:
    op.drop_index("ix_users_role", table_name="users")
    op.drop_table("users")
