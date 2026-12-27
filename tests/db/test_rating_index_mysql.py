"""Compare the optional location index against the composite ratings PK."""

import json

import pytest
from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from backend.infra.persistence.models import Location, Rating, User
from test_catch_api_mysql import _make_catch_location
from test_users import profile


def _explain(session, statement, params):
    plan = json.loads(session.scalar(text("EXPLAIN FORMAT=JSON " + statement), params))
    block = plan["query_block"]
    table = block.get("grouping_operation", block)["table"]
    return {
        "key": table.get("key"),
        "access": table["access_type"],
        "rows": table["rows_examined_per_scan"],
        "cost": block["cost_info"]["query_cost"],
    }


@pytest.mark.mysql_only
def test_rating_index_plans_and_cascades(user_database, capsys):
    indexes = inspect(user_database.engine).get_indexes("ratings")
    assert any(index["column_names"][0] == "user_id" for index in indexes)

    with user_database.sessions.begin() as session:
        session.execute(
            User.__table__.insert(),
            [profile(email=f"rater-{i}@example.test") for i in range(200)],
        )
        users = session.scalars(select(User.id).order_by(User.id)).all()
        locations = [
            int(_make_catch_location(session, f"Lake {i}")) for i in range(100)
        ]
        # Include both heavily rated and sparsely rated locations.
        session.execute(
            Rating.__table__.insert(),
            [
                {"location_id": location, "user_id": user, "value": 1 + j % 5}
                for i, location in enumerate(locations)
                for j, user in enumerate(users[: 200 if i < 20 else 5])
            ],
        )
        params = {"location": locations[0], "user": users[0]}
        queries = {
            "lookup": "SELECT value FROM ratings {hint} "
            "WHERE location_id = :location AND user_id = :user",
            "aggregate": "SELECT location_id, AVG(value), COUNT(user_id) "
            "FROM ratings {hint} GROUP BY location_id",
            "delete": "DELETE r FROM ratings AS r {hint} WHERE location_id = :location",
        }
        for name, query in queries.items():
            normal = _explain(session, query.format(hint=""), params)
            without = query.format(hint="IGNORE INDEX (ix_ratings_location_id)")
            alternative = _explain(session, without, params)
            assert alternative["key"] != "ix_ratings_location_id"
            with capsys.disabled():
                print(f"\nFV03 {name}: normal={normal} ignored={alternative}")
            if name != "delete":
                actual = session.execute(text(query.format(hint="")), params).all()
                expected = session.execute(text(without), params).all()
                assert sorted(actual) == sorted(expected)

        session.execute(delete(Location).where(Location.id == locations[0]))
        assert (
            session.scalar(
                select(func.count())
                .select_from(Rating)
                .where(Rating.location_id == locations[0])
            )
            == 0
        )
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(Rating(location_id=locations[0], user_id=users[0], value=1))
            session.flush()
        session.execute(delete(User).where(User.id == users[0]))
        assert (
            session.scalar(
                select(func.count())
                .select_from(Rating)
                .where(Rating.user_id == users[0])
            )
            == 0
        )
