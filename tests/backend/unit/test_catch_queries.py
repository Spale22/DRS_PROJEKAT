from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import OperationalError, TimeoutError
from sqlalchemy.orm import Session

from backend.infra.persistence.catch_queries import SqlAlchemyCatchQueries
from backend.services.catch_queries import (
    CatchRecord,
    LocationCatchCount,
    SpeciesCatchCount,
)
from backend.services.errors import Unavailable, ValidationError
from backend.services.resource_ids import parse_resource_id


@pytest.fixture
def query_adapter():
    session = MagicMock(spec=Session)
    session.__enter__.return_value = session
    sessions = Mock(return_value=session)
    return SqlAlchemyCatchQueries(sessions), sessions, session


@pytest.mark.parametrize(
    "value,expected",
    [
        (1, 1),
        ("42", 42),
        (2**64 - 1, 2**64 - 1),
        (str(2**64 - 1), 2**64 - 1),
    ],
)
def test_resource_ids_preserve_unsigned_bigint_precision(value, expected):
    assert parse_resource_id(value, "location_id") == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -1,
        2**64,
        str(2**64),
        "",
        "0",
        "01",
        "+1",
        " 1",
        "1.0",
        "１２",
        "9" * 100,
        1.0,
    ],
)
def test_invalid_resource_ids_are_rejected(value):
    with pytest.raises(ValidationError) as error:
        parse_resource_id(value, "location_id")
    assert set(error.value.fields) == {"location_id"}


@pytest.mark.parametrize(
    "method,field",
    [
        ("get_record", "location_id"),
        ("get_author_location_record", "author_id"),
        ("counts_by_author_locations", "author_id"),
    ],
)
def test_invalid_id_does_not_open_database_session(query_adapter, method, field):
    queries, sessions, _ = query_adapter
    with pytest.raises(ValidationError) as error:
        getattr(queries, method)(0)
    assert field in error.value.fields
    sessions.assert_not_called()


@pytest.mark.parametrize("method", ["get_record", "get_author_location_record"])
def test_record_maps_only_public_fields_and_preserves_decimal_precision(
    query_adapter, method
):
    queries, _, session = query_adapter
    row = {
        "id": 2**64 - 1,
        "location_id": 7,
        "location_name": "Lake",
        "species_id": 3,
        "species_name": "Carp",
        "user_id": None,
        "fisher_first_name": None,
        "fisher_last_name": None,
        "weight_kg": Decimal("2.345"),
        "length_cm": Decimal("42.50"),
        "caught_on": date(2025, 6, 1),
        "has_image": 1,
    }
    session.execute.return_value.mappings.return_value.one_or_none.return_value = row
    result = getattr(queries, method)("7")
    assert result == CatchRecord(
        id=str(2**64 - 1),
        location_id="7",
        location_name="Lake",
        species_id="3",
        species_name="Carp",
        user_id=None,
        fisher_first_name=None,
        fisher_last_name=None,
        weight_kg=Decimal("2.345"),
        length_cm=Decimal("42.50"),
        caught_on=date(2025, 6, 1),
        has_image=True,
    )
    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(dialect=mysql.dialect()))
    assert "ORDER BY catches.weight_kg DESC, catches.id ASC" in sql
    assert "LIMIT" in sql
    assert "LEFT OUTER JOIN users" in sql
    assert "catch_images.content" not in sql
    assert "users.password_hash" not in sql
    assert "users.email" not in sql
    predicate = (
        "catches.location_id" if method == "get_record" else "locations.author_id"
    )
    assert predicate in str(statement.whereclause)
    session.__exit__.assert_called_once()
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    "method,args",
    [
        ("get_record", (1,)),
        ("get_author_location_record", (1,)),
        ("most_caught_species", ()),
    ],
)
def test_missing_record_or_species_returns_none(query_adapter, method, args):
    queries, _, session = query_adapter
    session.execute.return_value.mappings.return_value.one_or_none.return_value = None
    assert getattr(queries, method)(*args) is None
    session.__exit__.assert_called_once()


def test_aggregate_projections_convert_ids_and_counts(query_adapter):
    queries, _, session = query_adapter
    result = session.execute.return_value
    result.scalar_one.return_value = 12
    assert queries.count() == 12

    species_row = {"species_id": 5, "species_name": "Carp", "catch_count": 12}
    result.mappings.return_value = [species_row]
    assert queries.counts_by_species() == [SpeciesCatchCount("5", "Carp", 12)]

    result.mappings.return_value = [
        {"location_id": 9, "location_name": "Lake", "catch_count": 0}
    ]
    assert queries.counts_by_author_locations(1) == [LocationCatchCount("9", "Lake", 0)]
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    "method,args",
    [
        ("get_record", (1,)),
        ("get_author_location_record", (1,)),
        ("count", ()),
        ("counts_by_species", ()),
        ("most_caught_species", ()),
        ("counts_by_author_locations", (1,)),
    ],
)
@pytest.mark.parametrize(
    "failure",
    [
        OperationalError("private SQL", {}, RuntimeError("private connection details")),
        TimeoutError("private database details"),
    ],
)
def test_database_failures_are_safe_and_release_session(
    query_adapter, method, args, failure
):
    queries, _, session = query_adapter
    session.execute.side_effect = failure
    with pytest.raises(Unavailable) as error:
        getattr(queries, method)(*args)
    assert "private" not in str(error.value)
    session.__exit__.assert_called_once()
    session.commit.assert_not_called()
