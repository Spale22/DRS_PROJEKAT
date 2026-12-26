"""Create catch records and their dependent images.

Revision ID: catch_models
Revises: location_ids_and_follows
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "catch_models"
down_revision = "location_ids_and_follows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table in ("users", "locations", "fish_species"):
        if not inspector.has_table(table):
            raise RuntimeError(f"Missing prerequisite table: {table}.")
        column = next(
            (item for item in inspector.get_columns(table) if item["name"] == "id"),
            None,
        )
        if (
            column is None
            or not isinstance(column["type"], mysql.BIGINT)
            or not column["type"].unsigned
            or column["nullable"]
            or tuple(inspector.get_pk_constraint(table)["constrained_columns"])
            != ("id",)
        ):
            raise RuntimeError(f"{table}.id must be a BIGINT UNSIGNED primary key.")
    for table in ("catches", "catch_images"):
        if inspector.has_table(table):
            raise RuntimeError(
                f"Unexpected existing table: {table}. Verify migration state."
            )

    op.create_table(
        "catches",
        sa.Column(
            "id", mysql.BIGINT(unsigned=True), primary_key=True, autoincrement=True
        ),
        sa.Column("user_id", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("location_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("species_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("weight_kg", sa.Numeric(8, 3), nullable=False),
        sa.Column("length_cm", sa.Numeric(7, 2), nullable=False),
        sa.Column("caught_on", sa.Date(), nullable=False),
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
        sa.CheckConstraint("weight_kg > 0", name="ck_catches_weight"),
        sa.CheckConstraint("length_cm > 0", name="ck_catches_length"),
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_catches_location_weight_id", "catches", ["location_id", "weight_kg", "id"]
    )
    op.create_index("ix_catches_user_caught_on", "catches", ["user_id", "caught_on"])
    op.create_index("ix_catches_species_id", "catches", ["species_id"])
    op.create_foreign_key(
        "fk_catches_user", "catches", "users", ["user_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        "fk_catches_location",
        "catches",
        "locations",
        ["location_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_catches_species",
        "catches",
        "fish_species",
        ["species_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "catch_images",
        sa.Column(
            "owner_id",
            mysql.BIGINT(unsigned=True),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("content", mysql.MEDIUMBLOB(), nullable=False),
        sa.Column("mime_type", sa.String(64), nullable=False),
        sa.Column("size_bytes", mysql.INTEGER(unsigned=False), nullable=False),
        sa.Column("width", mysql.INTEGER(unsigned=False), nullable=False),
        sa.Column("height", mysql.INTEGER(unsigned=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["catches.id"],
            name="fk_catch_images_owner",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 5242880", name="ck_catch_images_size"
        ),
        sa.CheckConstraint(
            "width > 0 AND height > 0", name="ck_catch_images_dimensions"
        ),
        mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("catch_images")
    op.drop_table("catches")
