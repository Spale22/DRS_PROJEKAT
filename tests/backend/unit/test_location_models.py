from backend.infra.persistence.models import Base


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


def test_location_coordinates_and_author_column_exist():
    location = Base.metadata.tables["locations"]
    assert {"id", "author_id", "latitude", "longitude", "weather_revision"} <= set(
        location.c.keys()
    )


def test_interaction_tables_use_composite_keys():
    for table_name in ("location_target_species", "location_tags", "ratings", "favorites", "follows"):
        table = Base.metadata.tables[table_name]
        assert table.primary_key.columns
