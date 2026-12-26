"""Protect catalog references and index chronological location comments.

Revision ID: catalog_integrity
Revises: location_media
"""

from alembic import op


revision = "catalog_integrity"
down_revision = "location_media"
branch_labels = None
depends_on = None


def _set_catalog_delete_rule(ondelete: str) -> None:
    for table, column, parent in (
        ("location_target_species", "species_id", "fish_species"),
        ("location_tags", "tag_id", "tags"),
    ):
        name = f"fk_{table}_{column}_{parent}"
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(name, table, parent, [column], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _set_catalog_delete_rule("RESTRICT")
    op.create_index(
        "ix_comments_location_created_id",
        "comments",
        ["location_id", "created_at", "id"],
    )
    op.drop_index("ix_comments_location_id", table_name="comments")


def downgrade() -> None:
    op.create_index("ix_comments_location_id", "comments", ["location_id"])
    op.drop_index("ix_comments_location_created_id", table_name="comments")
    _set_catalog_delete_rule("CASCADE")
