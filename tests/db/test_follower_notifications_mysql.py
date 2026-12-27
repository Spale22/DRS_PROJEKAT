import json
from threading import Event

import pytest
from sqlalchemy import delete, event
from sqlalchemy.orm import sessionmaker
from wsproto.events import TextMessage

from backend.infra.notifications.connections import Connection
from backend.infra.persistence.followers import SqlAlchemyFollowers
from backend.infra.persistence.models import Follow, User
from backend.services.realtime import CATCH_CREATED
from test_auth_sessions_mysql import login, real_websocket, session_app, token_data  # noqa: F401
from test_catch_queries_mysql import catch_data  # noqa: F401
from test_users import profile


@pytest.mark.mysql_only
def test_follower_lookup_filters_connected_users_in_sql(user_database, catch_data):
    location = catch_data["first"]
    second = catch_data["second"]
    follower = catch_data["fisher"]
    other = catch_data["other"]
    with user_database.sessions.begin() as session:
        offline = [
            User(**profile(email=f"offline{i}@example.test")) for i in range(100)
        ]
        session.add_all(offline)
        session.flush()
        session.add_all(
            Follow(user_id=user.id, location_id=location) for user in offline
        )
        session.add(Follow(user_id=follower, location_id=location))
        session.add(Follow(user_id=other, location_id=second))

    try:
        with user_database.engine.connect() as connection:
            read = SqlAlchemyFollowers(sessionmaker(bind=connection)).list_follower_ids
            statements = []

            @event.listens_for(connection, "before_cursor_execute")
            def capture(conn, cursor, statement, parameters, context, executemany):
                statements.append((statement, parameters))

            assert read(str(location), candidate_ids=frozenset()) == []
            assert not statements
            candidates = frozenset({str(follower), str(other)})
            assert read(str(location), candidate_ids=candidates) == [str(follower)]
            ((statement, parameters),) = statements
            assert "user_id IN" in statement
            assert len(parameters) == 3
    finally:
        with user_database.sessions.begin() as session:
            session.execute(
                delete(Follow).where(Follow.location_id.in_([location, second]))
            )


def test_catch_notifications_use_current_mysql_followers(
    session_app, catch_data, monkeypatch
):
    app, client, database, _ = session_app
    user_id = int(app.config["TEST_USER_ID"])
    first_location = catch_data["first"]
    second_location = catch_data["second"]
    authenticated = Event()
    original = Connection.authenticate

    def authenticate(connection, identity):
        original(connection, identity)
        authenticated.set()

    monkeypatch.setattr(Connection, "authenticate", authenticate)
    assert login(client).status_code == 200
    _, token = token_data(app, client)
    publisher = app.extensions["event_publisher"]
    first = {
        "location_id": str(first_location),
        "catch_id": str(catch_data["first_record"]),
    }
    second = {
        "location_id": str(second_location),
        "catch_id": str(catch_data["author_record"]),
    }
    try:
        with database.sessions.begin() as session:
            session.add(Follow(user_id=user_id, location_id=first_location))

        with real_websocket(app, token, monkeypatch) as events:
            assert authenticated.wait(timeout=3)
            assert publisher.publish_event(CATCH_CREATED, second)
            assert publisher.publish_event(CATCH_CREATED, first)
            message = next(events)
            assert isinstance(message, TextMessage)
            assert json.loads(message.data) == {"type": CATCH_CREATED, "data": first}

            with database.sessions.begin() as session:
                session.delete(session.get(Follow, (user_id, first_location)))
                session.add(Follow(user_id=user_id, location_id=second_location))

            assert publisher.publish_event(CATCH_CREATED, first)
            assert publisher.publish_event(CATCH_CREATED, second)
            message = next(events)
            assert isinstance(message, TextMessage)
            assert json.loads(message.data) == {"type": CATCH_CREATED, "data": second}
    finally:
        # The migration back to user follows requires an empty follows table.
        with database.sessions.begin() as session:
            session.execute(delete(Follow).where(Follow.user_id == user_id))
