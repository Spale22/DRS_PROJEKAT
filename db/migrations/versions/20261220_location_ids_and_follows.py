"""Align location identifiers and follows with BIGINT UNSIGNED schema.

Revision ID: location_ids_and_follows
Revises: author_requests
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "location_ids_and_follows"
down_revision = "author_requests"
branch_labels = None
depends_on = None


ID_COLUMNS = {
    "fish_species": (("id", True, False),),
    "tags": (("id", True, False),),
    "locations": (("id", True, False), ("author_id", False, True)),
    "location_target_species": (
        ("location_id", False, False),
        ("species_id", False, False),
    ),
    "location_tags": (("location_id", False, False), ("tag_id", False, False)),
    "ratings": (("location_id", False, False), ("user_id", False, False)),
    "favorites": (("user_id", False, False), ("location_id", False, False)),
    "comments": (
        ("id", True, False),
        ("location_id", False, False),
        ("user_id", False, True),
    ),
}

LOCATION_FOREIGN_KEYS = (
    ("location_target_species", "location_id", "locations", "id", "CASCADE"),
    ("location_target_species", "species_id", "fish_species", "id", "CASCADE"),
    ("location_tags", "location_id", "locations", "id", "CASCADE"),
    ("location_tags", "tag_id", "tags", "id", "CASCADE"),
    ("ratings", "location_id", "locations", "id", "CASCADE"),
    ("favorites", "location_id", "locations", "id", "CASCADE"),
    ("comments", "location_id", "locations", "id", "CASCADE"),
)

USER_FOREIGN_KEYS = (
    ("fk_locations_author_id_users", "locations", "author_id", "SET NULL"),
    ("fk_ratings_user_id_users", "ratings", "user_id", "CASCADE"),
    ("fk_favorites_user_id_users", "favorites", "user_id", "CASCADE"),
    ("fk_comments_user_id_users", "comments", "user_id", "SET NULL"),
)
FOLLOW_FOREIGN_KEYS = (
    ("follows", "user_id", "users", "id", "CASCADE"),
    ("follows", "location_id", "locations", "id", "CASCADE"),
)


def _assert_unsigned_user_id(bind):
    inspector = sa.inspect(bind)
    if not inspector.has_table("users"):
        raise RuntimeError(
            "Before applying location_ids_and_follows, the users migration "
            "must create users.id as BIGINT UNSIGNED"
        )

    columns = {column["name"]: column for column in inspector.get_columns("users")}
    if "id" not in columns:
        raise RuntimeError("Missing users.id")

    user_id = columns["id"]
    if (
        not isinstance(user_id["type"], mysql.BIGINT)
        or not bool(user_id["type"].unsigned)
        or user_id["nullable"]
    ):
        raise RuntimeError("users.id must be BIGINT UNSIGNED NOT NULL")
    if inspector.get_pk_constraint("users")["constrained_columns"] != ["id"]:
        raise RuntimeError("users.id must be the primary key")


def _assert_no_negative_ids(bind):
    for table_name, columns in ID_COLUMNS.items():
        table = sa.table(
            table_name,
            *[sa.column(column_name) for column_name, _, _ in columns],
        )
        for column_name, _, _ in columns:
            count = bind.execute(
                sa.select(sa.literal(1))
                .select_from(table)
                .where(table.c[column_name] < 0)
                .limit(1)
            ).first()
            if count is not None:
                raise RuntimeError(
                    f"Negative identifier found in {table_name}.{column_name}"
                )


def _assert_id_column_types(bind, *, unsigned):
    inspector = sa.inspect(bind)
    for table_name, columns in ID_COLUMNS.items():
        existing = {
            column["name"]: column for column in inspector.get_columns(table_name)
        }
        for column_name, autoincrement, nullable in columns:
            column = existing[column_name]
            if (
                not isinstance(column["type"], mysql.BIGINT)
                or bool(column["type"].unsigned) != unsigned
                or column["nullable"] != nullable
            ):
                expected = "unsigned" if unsigned else "signed"
                raise RuntimeError(
                    f"Expected {expected} BIGINT with matching nullability for "
                    f"{table_name}.{column_name}"
                )
            if autoincrement and not column.get("autoincrement", False):
                raise RuntimeError(
                    f"Expected auto-increment on {table_name}.{column_name}"
                )


def _assert_follows_schema(bind, *, location_follow):
    inspector = sa.inspect(bind)
    columns = {
        column["name"]: column for column in inspector.get_columns("follows")
    }
    expected_ids = (
        ("user_id", "location_id")
        if location_follow
        else ("follower_id", "followed_id")
    )
    if set(columns) != {*expected_ids, "created_at"}:
        raise RuntimeError("Unexpected follows columns in the preceding schema")
    primary_key = tuple(inspector.get_pk_constraint("follows")["constrained_columns"])
    if primary_key != expected_ids:
        raise RuntimeError("Unexpected follows primary key in the preceding schema")
    for column_name in expected_ids:
        column = columns[column_name]
        if (
            not isinstance(column["type"], mysql.BIGINT)
            or bool(column["type"].unsigned) != location_follow
            or column["nullable"]
        ):
            raise RuntimeError(
                f"Unexpected type or nullability for follows.{column_name}"
            )
    if columns["created_at"]["nullable"]:
        raise RuntimeError("follows.created_at must be NOT NULL")


def _expected_foreign_key_signatures(*, upgrading):
    expected = set(LOCATION_FOREIGN_KEYS)
    if upgrading:
        expected.update(
            (table_name, column_name, "users", "id", ondelete)
            for _, table_name, column_name, ondelete in USER_FOREIGN_KEYS
        )
        expected.update(FOLLOW_FOREIGN_KEYS)
    return expected


def _assert_foreign_key_layout(bind, *, upgrading):
    inspector = sa.inspect(bind)
    actual = set()
    for table_name in (*ID_COLUMNS, "follows"):
        for foreign_key in inspector.get_foreign_keys(table_name):
            constrained = foreign_key["constrained_columns"]
            referred = foreign_key["referred_columns"]
            if len(constrained) != 1 or len(referred) != 1:
                raise RuntimeError(
                    f"Unexpected composite foreign key on {table_name}"
                )
            actual.add(
                (
                    table_name,
                    constrained[0],
                    foreign_key["referred_table"],
                    referred[0],
                    (foreign_key.get("options", {}).get("ondelete") or "").upper(),
                )
            )
    if actual != _expected_foreign_key_signatures(upgrading=upgrading):
        raise RuntimeError(
            "Unexpected location foreign-key layout; inspect the database schema "
            "before applying this migration"
        )


def _assert_signed_bigint_capacity(bind):
    for table_name, columns in ID_COLUMNS.items():
        table = sa.table(
            table_name,
            *[sa.column(column_name) for column_name, _, _ in columns],
        )
        for column_name, autoincrement, _ in columns:
            count = bind.execute(
                sa.select(sa.literal(1))
                .select_from(table)
                .where(table.c[column_name] > 2**63 - 1)
                .limit(1)
            ).first()
            if count is not None:
                raise RuntimeError(
                    f"Identifier exceeds signed BIGINT in {table_name}.{column_name}"
                )
            if autoincrement:
                next_id = bind.execute(
                    sa.text(
                        "SELECT AUTO_INCREMENT FROM information_schema.tables "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table_name"
                    ),
                    {"table_name": table_name},
                ).scalar_one()
                if next_id is not None and next_id > 2**63 - 1:
                    raise RuntimeError(
                        f"Auto-increment counter exceeds signed BIGINT in {table_name}"
                    )


def _assert_no_orphan_user_ids(bind):
    users = sa.table("users", sa.column("id"))
    for _, table_name, column_name, _ in USER_FOREIGN_KEYS:
        child = sa.table(table_name, sa.column(column_name))
        orphan = (
            sa.select(sa.literal(1))
            .select_from(child.outerjoin(users, child.c[column_name] == users.c.id))
            .where(
                child.c[column_name].is_not(None),
                users.c.id.is_(None),
            )
            .limit(1)
        )
        if bind.execute(orphan).first() is not None:
            raise RuntimeError(f"Orphan user reference in {table_name}.{column_name}")


def _assert_follows_empty(bind):
    follows = sa.table("follows")
    if bind.execute(
        sa.select(sa.literal(1)).select_from(follows).limit(1)
    ).first() is not None:
        raise RuntimeError(
            "Cannot change the follows relation while rows exist; "
            "export or migrate them explicitly before running this migration"
        )


def _drop_foreign_keys(bind):
    inspector = sa.inspect(bind)
    foreign_keys = {}
    for table_name in (*ID_COLUMNS, "follows"):
        foreign_keys[table_name] = inspector.get_foreign_keys(table_name)
        for foreign_key in foreign_keys[table_name]:
            name = foreign_key["name"]
            if not name:
                raise RuntimeError(
                    f"Cannot alter an unnamed foreign key on {table_name}"
                )
            op.drop_constraint(name, table_name, type_="foreignkey")
    return foreign_keys


def _alter_id_columns(upgrading):
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table_name, columns in ID_COLUMNS.items():
        existing = {
            column["name"]: column for column in inspector.get_columns(table_name)
        }
        for column_name, autoincrement, nullable in columns:
            if column_name not in existing:
                raise RuntimeError(f"Missing {table_name}.{column_name}")
            op.alter_column(
                table_name,
                column_name,
                existing_type=existing[column_name]["type"],
                type_=mysql.BIGINT(unsigned=upgrading),
                existing_nullable=nullable,
                existing_autoincrement=autoincrement,
            )


def _create_location_foreign_keys():
    for table_name, column_name, remote_table, remote_column, ondelete in LOCATION_FOREIGN_KEYS:
        op.create_foreign_key(
            f"fk_{table_name}_{column_name}_{remote_table}",
            table_name,
            remote_table,
            [column_name],
            [remote_column],
            ondelete=ondelete,
        )


def _create_user_foreign_keys():
    for name, table_name, column_name, ondelete in USER_FOREIGN_KEYS:
        op.create_foreign_key(
            name,
            table_name,
            "users",
            [column_name],
            ["id"],
            ondelete=ondelete,
        )


def _create_follow_foreign_keys_for_unsigned_schema():
    op.create_foreign_key(
        "fk_follows_user_id_users",
        "follows",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_follows_location_id_locations",
        "follows",
        "locations",
        ["location_id"],
        ["id"],
        ondelete="CASCADE",
    )

def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    missing = (set(ID_COLUMNS) | {"users", "follows"}) - set(
        inspector.get_table_names()
    )
    if missing:
        raise RuntimeError(
            f"Missing prerequisite tables: {', '.join(sorted(missing))}"
        )

    _assert_unsigned_user_id(bind)
    _assert_id_column_types(bind, unsigned=False)
    _assert_follows_schema(bind, location_follow=False)
    _assert_foreign_key_layout(bind, upgrading=False)
    _assert_no_negative_ids(bind)
    _assert_no_orphan_user_ids(bind)
    _assert_follows_empty(bind)

    _drop_foreign_keys(bind)
    op.drop_table("follows")
    _alter_id_columns(upgrading=True)

    _create_location_foreign_keys()
    _create_user_foreign_keys()

    op.create_table(
        "follows",
        sa.Column("user_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column("location_id", mysql.BIGINT(unsigned=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("user_id", "location_id"),
    )
    op.create_index("ix_follows_location_id", "follows", ["location_id"])
    _create_follow_foreign_keys_for_unsigned_schema()


def downgrade():
    bind = op.get_bind()
    _assert_unsigned_user_id(bind)
    _assert_id_column_types(bind, unsigned=True)
    _assert_follows_schema(bind, location_follow=True)
    _assert_foreign_key_layout(bind, upgrading=True)
    _assert_follows_empty(bind)
    _assert_signed_bigint_capacity(bind)

    _drop_foreign_keys(bind)
    op.drop_table("follows")
    _alter_id_columns(upgrading=False)

    _create_location_foreign_keys()

    op.create_table(
        "follows",
        sa.Column("follower_id", mysql.BIGINT(unsigned=False), nullable=False),
        sa.Column("followed_id", mysql.BIGINT(unsigned=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("follower_id <> followed_id", name="ck_follows_not_self"),
        sa.PrimaryKeyConstraint("follower_id", "followed_id"),
        sa.UniqueConstraint(
            "follower_id",
            "followed_id",
            name="uq_follows_pair",
        ),
    )
    op.create_index("ix_follows_followed_id", "follows", ["followed_id"])
