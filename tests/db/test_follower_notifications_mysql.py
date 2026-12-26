import json
from threading import Event

from sqlalchemy import delete
from wsproto.events import TextMessage

from backend.infra.notifications.connections import Connection
from backend.infra.persistence.models import Follow
from backend.services.realtime import CATCH_CREATED
from test_auth_sessions_mysql import login, real_websocket, session_app, token_data  # noqa: F401
from test_catch_queries_mysql import catch_data  # noqa: F401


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
