"""Add private author request history.

Revision ID: author_requests
Revises: user_identities
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "author_requests"
down_revision = "user_identities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "role_requests",
        sa.Column(
            "id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
        ),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("rejection_reason", sa.String(1000), nullable=True),
        sa.Column("decided_by", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_role_requests_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["users.id"],
            name="fk_role_requests_decided_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_role_requests_status",
        ),
        sa.CheckConstraint(
            "(status = 'rejected' AND rejection_reason IS NOT NULL AND CHAR_LENGTH(TRIM(rejection_reason)) > 0) "
            "OR (status <> 'rejected' AND rejection_reason IS NULL)",
            name="ck_role_requests_reason",
        ),
        sa.CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL) "
            "OR (status <> 'pending' AND decided_at IS NOT NULL)",
            name="ck_role_requests_decision",
        ),
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_role_requests_status_created_at", "role_requests", ["status", "created_at"]
    )
    op.create_index(
        "ix_role_requests_user_id_status", "role_requests", ["user_id", "status"]
    )


def downgrade() -> None:
    op.drop_table("role_requests")
