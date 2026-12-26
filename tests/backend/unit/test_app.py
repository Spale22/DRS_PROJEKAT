import pytest
from flask import Blueprint, abort, request
from marshmallow import Schema, fields
from redis import Redis
from redis.exceptions import TimeoutError as RedisTimeout

from backend.bootstrap.config import database_url
from backend.infra.persistence.database import Database
from backend.services.cache import CacheUnavailable
from backend.services.errors import (
    Conflict,
    Forbidden,
    NotFound,
    Unavailable,
    ValidationError,
)


def test_registers_nested_blueprints(app_factory):
    def configure(app, api, database):
        assert app.extensions["database"] is database
        assert isinstance(app.extensions["redis"], Redis)
        assert app.extensions["cache"] is not None
        module = Blueprint("example", __name__, url_prefix="/example")

        @module.get("")
        def endpoint():
            return {"value": 1}

        api.register_blueprint(module)

    client = app_factory(configure_api=configure).test_client()
    assert client.get("/api/v1/example").json == {"value": 1}
    assert client.get("/example").status_code == 404


def test_liveness_checks_no_dependencies(app_factory, monkeypatch):
    def fail_if_called(_dependency):
        pytest.fail("Liveness attempted to access a dependency")

    monkeypatch.setattr(Database, "is_ready", fail_if_called)
    monkeypatch.setattr(Redis, "ping", fail_if_called)
    client = app_factory().test_client()
    assert client.get("/health/live").json == {"status": "live"}


@pytest.mark.parametrize(
    ("sql_ready", "redis_ready", "extra_ready", "status"),
    [
        (True, True, True, 200),
        (False, True, True, 503),
        (True, False, True, 503),
        (True, True, False, 503),
    ],
)
def test_readiness_checks_dependencies(
    app_factory, monkeypatch, sql_ready, redis_ready, extra_ready, status
):
    def ping(_client):
        if not redis_ready:
            raise RedisTimeout("private connection details")
        return True

    monkeypatch.setattr(Database, "is_ready", lambda _: sql_ready)
    monkeypatch.setattr(Redis, "ping", ping)
    client = app_factory(readiness_checks=(lambda: extra_ready,)).test_client()
    response = client.get("/health/ready")
    assert response.status_code == status
    assert response.json == {"status": "ready" if status == 200 else "unavailable"}


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (NotFound("Resource missing."), 404, "not_found"),
        (Forbidden("Access denied."), 403, "forbidden"),
        (Conflict("Resource already exists."), 409, "conflict"),
        (Unavailable("Dependency unavailable."), 503, "unavailable"),
        (CacheUnavailable(), 503, "unavailable"),
        (
            ValidationError("Invalid input.", {"name": "Required."}),
            422,
            "validation_error",
        ),
    ],
)
def test_maps_application_errors(app_factory, error, status, code):
    def configure(_app, api, _database):
        @api.get("/failure")
        def failure():
            raise error

    response = app_factory(configure_api=configure).test_client().get("/api/v1/failure")
    assert response.status_code == status
    assert response.json["error"]["code"] == code
    assert response.json["error"]["message"] == str(error)
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    if isinstance(error, ValidationError):
        assert response.json["error"]["fields"] == error.fields


def test_preserves_http_headers_and_maps_transport_validation(app_factory):
    class Input(Schema):
        name = fields.String(required=True)

    def configure(_app, api, _database):
        @api.post("/validate")
        def validate():
            return Input().load(request.get_json())

    client = app_factory(configure_api=configure).test_client()
    wrong_method = client.get("/api/v1/validate")
    assert wrong_method.status_code == 405
    assert "POST" in wrong_method.headers["Allow"]
    assert wrong_method.json["error"]["code"] == "method_not_allowed"
    assert (
        client.post(
            "/api/v1/validate", data="{", content_type="application/json"
        ).status_code
        == 400
    )
    response = client.post("/api/v1/validate", json={})
    assert response.status_code == 422
    assert "name" in response.json["error"]["fields"]


def test_hides_unexpected_error_details(app_factory, caplog):
    def configure(_app, api, _database):
        @api.get("/failure")
        def failure():
            raise RuntimeError("private connection details")

        @api.get("/aborted")
        def aborted():
            abort(500, description="private connection details")

    client = app_factory(configure_api=configure).test_client()
    for path in ("/failure", "/aborted"):
        response = client.get(f"/api/v1{path}")
        assert response.status_code == 500
        assert response.json["error"]["code"] == "internal_error"
        assert "private connection details" not in response.get_data(as_text=True)
    assert "private connection details" not in caplog.text


def test_database_url_handles_encoded_passwords():
    url = database_url("mysql+mysqlconnector://test:p%25ss@localhost/fishing_test")
    assert url.password == "p%ss"
    with pytest.raises(ValueError, match="DATABASE_URL"):
        database_url("invalid-private-connection-string")
