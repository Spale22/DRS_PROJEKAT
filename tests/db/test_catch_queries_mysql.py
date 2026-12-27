"""Record and aggregate checks against disposable MySQL data."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import delete

from backend.infra.persistence.catch_queries import SqlAlchemyCatchQueries
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    FishSpecies,
    Location,
    Rating,
    User,
)
from backend.infra.persistence.report_statistics import SqlAlchemySiteStatistics
from backend.services.catch_queries import LocationCatchCount, SpeciesCatchCount
from backend.services.report_statistics import SiteStatistics, read_catch_statistics
from test_catches_mysql import TEST_IMAGE
from test_users import profile

pytestmark = pytest.mark.mysql_only


@pytest.fixture
def catch_data(user_database):
    with user_database.sessions.begin() as session:
        author = User(**profile(email="records-author@example.test", role="author"))
        other = User(**profile(email="records-other@example.test", role="author"))
        fisher = User(
            **profile(
                email="records-fisher@example.test",
                first_name="Test",
                last_name="Fisher",
                role="fisher",
            )
        )
        zander = FishSpecies(name="Zander")
        carp = FishSpecies(name="Carp")
        unused = FishSpecies(name="Unused")
        session.add_all([author, other, fisher, zander, carp, unused])
        session.flush()

        def add_location(owner_id, name):
            row = Location(
                author_id=owner_id,
                name=name,
                latitude=44,
                longitude=20,
                water_type="river",
                recommended_season="spring",
                recommended_time_of_day="morning",
                duration_minutes=60,
                difficulty="beginner",
                recommended_fisher_count=1,
                equipment_bait="Bait",
                technique_steps="Cast",
            )
            session.add(row)
            session.flush()
            return row

        first = add_location(author.id, "First location")
        second = add_location(author.id, "Second location")
        empty = add_location(author.id, "Empty location")
        outside = add_location(other.id, "Other author's location")
        orphan = add_location(None, "Orphaned location")

        first.target_species.extend([zander, carp])
        session.add_all(
            [
                Rating(location_id=first.id, user_id=fisher.id, value=4),
                Rating(location_id=first.id, user_id=other.id, value=5),
            ]
        )

        def add_catch(owner_id, location, species, weight, length="40.00", day=1):
            row = Catch(
                user_id=owner_id,
                location_id=location.id,
                species_id=species.id,
                weight_kg=Decimal(weight),
                length_cm=Decimal(length),
                caught_on=date(2025, 6, day),
            )
            session.add(row)
            session.flush()
            return row.id

        smaller = add_catch(fisher.id, first, zander, "6.000")
        first_record = add_catch(None, first, carp, "8.500", "31.25")
        first_tie = add_catch(author.id, first, zander, "8.500", "60.00", 2)
        session.add(
            CatchImage(
                owner_id=first_record,
                content=TEST_IMAGE,
                mime_type="image/png",
                size_bytes=len(TEST_IMAGE),
                width=1,
                height=1,
            )
        )

        author_record = add_catch(fisher.id, second, zander, "9.250")
        author_tie = add_catch(None, second, carp, "9.250", "80.00", 3)
        outside_record = add_catch(author.id, outside, carp, "20.000")
        add_catch(other.id, outside, zander, "3.000")
        orphan_record = add_catch(None, orphan, carp, "30.000")

        return {
            "author": author.id,
            "other": other.id,
            "fisher": fisher.id,
            "first": first.id,
            "second": second.id,
            "empty": empty.id,
            "outside": outside.id,
            "orphan": orphan.id,
            "zander": zander.id,
            "carp": carp.id,
            "unused": unused.id,
            "smaller": smaller,
            "first_record": first_record,
            "first_tie": first_tie,
            "author_record": author_record,
            "author_tie": author_tie,
            "outside_record": outside_record,
            "orphan_record": orphan_record,
        }


def test_location_record_uses_weight_then_id_and_includes_anonymous_catches(
    user_database,
    catch_data,
):
    data = catch_data
    queries = SqlAlchemyCatchQueries(user_database.sessions)

    record = queries.get_record(str(data["first"]))
    assert record.id == str(data["first_record"])
    assert record.location_id == str(data["first"])
    assert record.species_id == str(data["carp"])
    assert record.species_name == "Carp"
    assert record.weight_kg == Decimal("8.500")
    assert record.length_cm == Decimal("31.25")
    assert record.caught_on == date(2025, 6, 1)
    assert record.user_id is None
    assert record.fisher_first_name is None
    assert record.fisher_last_name is None
    assert record.has_image is True
    assert queries.get_record(data["empty"]) is None
    assert queries.get_record(data["orphan"]).id == str(data["orphan_record"])


def test_author_record_is_based_on_location_ownership_not_catch_ownership(
    user_database,
    catch_data,
):
    data = catch_data
    queries = SqlAlchemyCatchQueries(user_database.sessions)

    record = queries.get_author_location_record(str(data["author"]))
    assert record.id == str(data["author_record"])
    assert record.location_id == str(data["second"])
    assert record.user_id == str(data["fisher"])
    assert (record.fisher_first_name, record.fisher_last_name) == ("Test", "Fisher")
    assert record.has_image is False
    assert queries.get_author_location_record(data["other"]).id == str(
        data["outside_record"]
    )
    assert queries.get_author_location_record(data["fisher"]) is None

    with user_database.sessions.begin() as session:
        session.get(Catch, data["first_record"]).weight_kg = Decimal("9.250")

    record = queries.get_author_location_record(data["author"])
    assert record.id == str(data["first_record"])
    assert record.user_id is None


def test_statistics_include_anonymous_catches_and_do_not_multiply_joined_rows(
    user_database,
    catch_data,
):
    data = catch_data
    queries = SqlAlchemyCatchQueries(user_database.sessions)
    assert queries.count() == 8
    assert data["zander"] < data["carp"]

    expected_species = [
        SpeciesCatchCount(str(data["carp"]), "Carp", 4),
        SpeciesCatchCount(str(data["zander"]), "Zander", 4),
    ]
    assert queries.counts_by_species() == expected_species
    assert queries.most_caught_species() == expected_species[0]
    assert queries.counts_by_author_locations(str(data["author"])) == [
        LocationCatchCount(str(data["first"]), "First location", 3),
        LocationCatchCount(str(data["second"]), "Second location", 2),
        LocationCatchCount(str(data["empty"]), "Empty location", 0),
    ]
    assert queries.counts_by_author_locations(data["fisher"]) == []


def test_records_and_counts_reflect_committed_updates_deletion_and_rollback(
    user_database,
    catch_data,
):
    data = catch_data
    queries = SqlAlchemyCatchQueries(user_database.sessions)

    with user_database.sessions() as session:
        session.get(Catch, data["smaller"]).weight_kg = Decimal("15.000")
        session.flush()
        session.rollback()
    assert queries.get_record(data["first"]).id == str(data["first_record"])

    with user_database.sessions.begin() as session:
        session.get(Catch, data["smaller"]).weight_kg = Decimal("15.000")
    assert queries.get_record(data["first"]).id == str(data["smaller"])
    assert queries.get_author_location_record(data["author"]).id == str(data["smaller"])

    with user_database.sessions.begin() as session:
        session.execute(delete(Catch).where(Catch.id == data["smaller"]))
    assert queries.get_record(data["first"]).id == str(data["first_record"])
    assert queries.get_author_location_record(data["author"]).id == str(
        data["author_record"]
    )
    assert queries.count() == 7

    with user_database.sessions.begin() as session:
        session.execute(delete(Location).where(Location.id == data["second"]))
    assert queries.get_author_location_record(data["author"]).id == str(
        data["first_record"]
    )
    assert queries.count() == 5


def test_empty_database_returns_empty_aggregates_and_no_records(user_database):
    queries = SqlAlchemyCatchQueries(user_database.sessions)
    assert SqlAlchemySiteStatistics(user_database.sessions).read() == SiteStatistics(
        0, 0, 0, 0, None
    )
    catches = read_catch_statistics(queries)
    assert catches.total_catches == 0
    assert catches.most_common_species is None
    assert queries.get_record(1) is None
    assert queries.get_author_location_record(1) is None
    assert queries.count() == 0
    assert queries.counts_by_species() == []
    assert queries.most_caught_species() is None
    assert queries.counts_by_author_locations(1) == []
