from sqlalchemy.dialects import mysql

from backend.infra.persistence.models import Base
from backend.infra.persistence.models.base import Base as DirectBase


EXPECTED_TABLES = {
    "locations",
    "fish_species",
    "location_target_species",
    "tags",
    "location_tags",
    "ratings",
    "favorites",
    "follows",
    "comments",
}


def test_b01_metadata_contains_location_models():
    assert EXPECTED_TABLES.issubset(Base.metadata.tables)
    assert DirectBase is Base


def test_location_coordinates_and_author_column_exist():
    location = Base.metadata.tables["locations"]
    assert {"id", "author_id", "latitude", "longitude", "weather_revision"} <= set(
        location.c.keys()
    )


def test_interaction_tables_use_composite_keys():
    for table_name in (
        "location_target_species",
        "location_tags",
        "ratings",
        "favorites",
        "follows",
    ):
        table = Base.metadata.tables[table_name]
        assert table.primary_key.columns


def test_location_and_species_ids_use_unsigned_bigint_foreign_keys():
    unsigned_id_columns = {
        "fish_species": ("id",),
        "tags": ("id",),
        "locations": ("id", "author_id"),
        "location_target_species": ("location_id", "species_id"),
        "location_tags": ("location_id", "tag_id"),
        "ratings": ("location_id", "user_id"),
        "favorites": ("location_id", "user_id"),
        "follows": ("user_id", "location_id"),
        "comments": ("id", "location_id", "user_id"),
    }

    for table_name, column_names in unsigned_id_columns.items():
        table = Base.metadata.tables[table_name]
        for column_name in column_names:
            column_type = table.c[column_name].type
            assert isinstance(column_type, mysql.BIGINT)
            assert column_type.unsigned is True


def test_follows_are_location_subscriptions():
    follows = Base.metadata.tables["follows"]
    assert set(follows.primary_key.columns.keys()) == {"user_id", "location_id"}
    assert {
        (foreign_key.parent.name, foreign_key.target_fullname)
        for foreign_key in follows.foreign_keys
    } == {
        ("user_id", "users.id"),
        ("location_id", "locations.id"),
    }
