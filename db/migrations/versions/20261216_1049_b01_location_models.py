"""B01 location, interaction and dictionary models.

Revision ID: b01_location_models
Revises:
Create Date: 2026-12-16 10:49:00
"""

from alembic import op
import sqlalchemy as sa


revision = "b01_location_models"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fish_species",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.UniqueConstraint("name", name="uq_fish_species_name"),
    )

    op.create_table(
        "tags",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.UniqueConstraint("code", name="uq_tags_code"),
        sa.UniqueConstraint("name", name="uq_tags_name"),
    )

    op.create_table(
        "locations",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("author_id", sa.BigInteger(), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=False),
        sa.Column("water_type", sa.String(length=50), nullable=False),
        sa.Column("recommended_season", sa.String(length=100), nullable=False),
        sa.Column("recommended_time_of_day", sa.String(length=100), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("recommended_fisher_count", sa.Integer(), nullable=False),
        sa.Column("equipment_bait", sa.Text(), nullable=False),
        sa.Column("technique_steps", sa.Text(), nullable=False),
        sa.Column("weather_revision", sa.Integer(), nullable=False, server_default="1"),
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
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_locations_latitude"),
        sa.CheckConstraint(
            "longitude BETWEEN -180 AND 180", name="ck_locations_longitude"
        ),
        sa.CheckConstraint("duration_minutes > 0", name="ck_locations_duration"),
        sa.CheckConstraint(
            "recommended_fisher_count > 0",
            name="ck_locations_fisher_count",
        ),
        sa.CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_locations_difficulty",
        ),
    )
    op.create_index("ix_locations_author_id", "locations", ["author_id"])
    op.create_index("ix_locations_water_type", "locations", ["water_type"])

    op.create_table(
        "location_target_species",
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("species_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["species_id"],
            ["fish_species.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("location_id", "species_id"),
    )

    op.create_table(
        "location_tags",
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("tag_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"],
            ["tags.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("location_id", "tag_id"),
    )

    op.create_table(
        "ratings",
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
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
        sa.CheckConstraint("value BETWEEN 1 AND 5", name="ck_ratings_value"),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("location_id", "user_id"),
    )
    op.create_index("ix_ratings_location_id", "ratings", ["location_id"])

    op.create_table(
        "favorites",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "location_id"),
    )
    op.create_index("ix_favorites_location_id", "favorites", ["location_id"])

    op.create_table(
        "follows",
        sa.Column("follower_id", sa.BigInteger(), nullable=False),
        sa.Column("followed_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("follower_id <> followed_id", name="ck_follows_not_self"),
        sa.UniqueConstraint("follower_id", "followed_id", name="uq_follows_pair"),
        sa.PrimaryKeyConstraint("follower_id", "followed_id"),
    )
    op.create_index("ix_follows_followed_id", "follows", ["followed_id"])

    op.create_table(
        "comments",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.String(length=150), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("CHAR_LENGTH(title) <= 150", name="ck_comments_title"),
        sa.CheckConstraint("CHAR_LENGTH(body) <= 5000", name="ck_comments_body"),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_comments_location_id", "comments", ["location_id"])
    op.create_index("ix_comments_user_id", "comments", ["user_id"])

    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("users"):
        op.create_foreign_key(
            "fk_locations_author_id_users",
            "locations",
            "users",
            ["author_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_foreign_key(
            "fk_ratings_user_id_users",
            "ratings",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.create_foreign_key(
            "fk_favorites_user_id_users",
            "favorites",
            "users",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.create_foreign_key(
            "fk_follows_follower_id_users",
            "follows",
            "users",
            ["follower_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.create_foreign_key(
            "fk_follows_followed_id_users",
            "follows",
            "users",
            ["followed_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.create_foreign_key(
            "fk_comments_user_id_users",
            "comments",
            "users",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    op.drop_table("comments")
    op.drop_table("follows")
    op.drop_table("favorites")
    op.drop_table("ratings")
    op.drop_table("location_tags")
    op.drop_table("location_target_species")
    op.drop_table("locations")
    op.drop_table("tags")
    op.drop_table("fish_species")
