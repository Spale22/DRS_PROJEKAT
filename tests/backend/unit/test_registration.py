from datetime import date, datetime
from unittest.mock import Mock

import pytest

from backend.bootstrap.config import RedisSettings, Settings, database_url
from backend.domain.users import InvalidRegistration, RegistrationData
from backend.services.errors import Conflict, Unavailable, ValidationError
from backend.services.identity import RegisteredUser, RegistrationService
from backend.services.profile import validate_changes


TODAY = date(2026, 12, 18)
ORIGIN = "http://localhost:5173"


def registration(**changes):
    values = dict(
        first_name=" Nikola ",
        last_name=" Krsmanović ",
        email=" Nikola@Example.test ",
        birth_date=date(2000, 5, 20),
        gender="muski",
        country="Srbija",
        street="Primer ulice",
        street_number="12A",
        password=" Original password ",
    )
    values.update(changes)
    return RegistrationData(**values)


def test_validation_normalizes_profile_but_preserves_password_and_house_number():
    data = registration().validated(TODAY)
    assert (data.first_name, data.last_name, data.email) == (
        "Nikola",
        "Krsmanović",
        "nikola@example.test",
    )
    assert data.password == " Original password "
    assert data.street_number == "12A"
    assert data.password not in repr(data)
    assert data.email not in repr(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("first_name", " "),
        ("last_name", "x" * 101),
        ("email", "not-an-email"),
        ("email", "x" * 254 + "@example.test"),
        ("birth_date", date(999, 12, 31)),
        ("birth_date", date(2026, 12, 19)),
        ("birth_date", datetime(2000, 1, 1)),
        ("gender", None),
        ("country", "x" * 101),
        ("street", "x" * 151),
        ("street_number", "x" * 21),
        ("password", "short"),
        ("password", "x" * 129),
        ("password", " " * 8),
        ("password", None),
    ],
)
def test_invalid_registration_reports_the_field_without_echoing_input(field, value):
    with pytest.raises(InvalidRegistration) as raised:
        registration(**{field: value}).validated(TODAY)
    assert field in raised.value.fields
    assert str(raised.value) == "Podaci za registraciju nisu ispravni."
    if field != "password":
        with pytest.raises(ValidationError) as patch_error:
            validate_changes({field: value}, TODAY)
        assert patch_error.value.fields == raised.value.fields


def test_registration_and_partial_updates_normalize_shared_fields_identically():
    fields = {
        "email": " Nikola@Example.test ",
        "street_number": " 12A ",
        "first_name": " Nikola ",
        "birth_date": date(1000, 1, 1),
    }
    registered = registration(**fields).validated(TODAY)
    assert validate_changes(fields, TODAY) == {
        key: getattr(registered, key) for key in fields
    }


class FakeUow:
    def __init__(self):
        self.users = Mock()
        self.commit = Mock()
        self.exited = False

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.exited = True


def test_service_hashes_validated_password_and_commits_one_identity():
    uow = FakeUow()
    uow.users.add.return_value = RegisteredUser(
        "9007199254740993", "nikola@example.test", "fisher"
    )
    hasher = Mock(return_value="scrypt:test-hash")
    service = RegistrationService(lambda: uow, hasher, today=lambda: TODAY)
    result = service.register(registration())
    hasher.assert_called_once_with(" Original password ")
    data, password_hash = uow.users.add.call_args.args
    assert data.email == "nikola@example.test"
    assert password_hash == "scrypt:test-hash"
    assert result.id == "9007199254740993"
    uow.commit.assert_called_once_with()
    assert uow.exited


def test_service_rejects_invalid_input_before_hashing_or_opening_uow():
    factory, hasher = Mock(), Mock()
    service = RegistrationService(factory, hasher, today=lambda: TODAY)
    with pytest.raises(ValidationError) as raised:
        service.register(registration(password="short"))
    assert "password" in raised.value.fields
    factory.assert_not_called()
    hasher.assert_not_called()


def test_registration_budget_is_checked_after_validation_and_before_hashing():
    uow = FakeUow()
    uow.users.add.return_value = RegisteredUser(
        "42", "nikola@example.test", "fisher"
    )
    hasher = Mock(return_value="hash")
    budget = Mock()
    service = RegistrationService(
        lambda: uow,
        hasher,
        budget,
        today=lambda: TODAY,
    )
    result = service.register(registration(), client_ip="192.0.2.10")
    budget.check_registration.assert_called_once_with("192.0.2.10")
    hasher.assert_called_once_with(" Original password ")
    assert result.id == "42"


def test_service_does_not_commit_a_duplicate_or_hide_commit_failure():
    uow = FakeUow()
    uow.users.add.side_effect = Conflict("Duplicate email.")
    service = RegistrationService(lambda: uow, lambda _: "hash", today=lambda: TODAY)
    with pytest.raises(Conflict):
        service.register(registration())
    uow.commit.assert_not_called()
    uow.users.add.side_effect = None
    uow.commit.side_effect = Unavailable("Database unavailable.")
    with pytest.raises(Unavailable):
        service.register(registration())


@pytest.fixture
def registration_transport(app_factory, monkeypatch):
    service = Mock()
    service.register.return_value = RegisteredUser(
        "42", "nikola@example.test", "fisher"
    )
    monkeypatch.setattr(
        "backend.bootstrap.identity.RegistrationService", lambda *_args: service
    )
    settings = Settings(
        database_url("mysql+mysqlconnector://test@localhost/fishing_test"),
        RedisSettings("redis://localhost:6379/0"),
        allowed_origins=(ORIGIN,),
    )
    app = app_factory(settings=settings)
    return app.test_client(), service


def payload(**changes):
    values = dict(registration().__dict__, birth_date="2000-05-20")
    values.update(changes)
    return values


def test_registered_route_returns_only_public_confirmation_and_no_auth_cookies(
    registration_transport,
):
    client, service = registration_transport
    response = client.post(
        "/api/v1/auth/register", json=payload(), headers={"Origin": ORIGIN}
    )
    assert response.status_code == 201
    assert response.json == {
        "id": "42",
        "email": "nikola@example.test",
        "role": "fisher",
    }
    assert response.headers["Cache-Control"] == "no-store"
    assert not response.headers.getlist("Set-Cookie")
    assert response.headers["X-Request-ID"]
    assert service.register.call_args.args[0].birth_date == date(2000, 5, 20)
    assert service.register.call_args.args[0].email == "nikola@example.test"


@pytest.mark.parametrize(
    "origin",
    [None, "null", "http://untrusted.example", "http://localhost:5173.attacker.test"],
)
def test_registration_rejects_untrusted_or_missing_origin_before_service(
    registration_transport, origin
):
    client, service = registration_transport
    headers = {} if origin is None else {"Origin": origin}
    assert (
        client.post(
            "/api/v1/auth/register", json=payload(), headers=headers
        ).status_code
        == 403
    )
    service.register.assert_not_called()


@pytest.mark.parametrize(
    ("data", "content_type", "status"),
    [
        ("{}", "text/plain", 415),
        ("{", "application/json", 400),
        ("[]", "application/json", 422),
        ("null", "application/json", 422),
    ],
)
def test_registration_rejects_bad_transport_input(
    registration_transport, data, content_type, status
):
    client, service = registration_transport
    response = client.post(
        "/api/v1/auth/register",
        data=data,
        content_type=content_type,
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == status
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    service.register.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "admin"},
        {"auth_version": 100},
        {"password_hash": "supplied-hash"},
        {"birth_date": "2000-5-20"},
        {"birth_date": "2000-02-30"},
        {"street_number": 12},
    ],
)
def test_registration_rejects_forbidden_fields_and_invalid_dates(
    registration_transport, changes
):
    client, service = registration_transport
    response = client.post(
        "/api/v1/auth/register", json=payload(**changes), headers={"Origin": ORIGIN}
    )
    assert response.status_code == 422
    service.register.assert_not_called()
