from dataclasses import asdict
from unittest.mock import Mock

import pytest
from redis.exceptions import ConnectionError

from backend.infra.redis.login import RedisLoginAttempts
from backend.infra.security.passwords import PasswordVerifier, hash_password
from backend.services.errors import Unavailable, ValidationError
from backend.services.login import (
    InvalidCredentials,
    LoginAccount,
    LoginService,
    LoginThrottled,
)


@pytest.fixture
def login():
    accounts, attempts, verifier = Mock(), Mock(), Mock(return_value=True)
    accounts.by_email.return_value = LoginAccount(
        "9007199254740993", "author", 7, "private-hash"
    )
    return LoginService(accounts, attempts, verifier), accounts, attempts, verifier


def test_login_normalizes_email_and_ip_preserves_password_and_returns_no_secrets(login):
    service, accounts, attempts, verifier = login
    result = service.authenticate(
        " Nikola@Example.test ", " Original password ", client_ip="::ffff:192.0.2.1"
    )
    attempts.check.assert_called_once_with("nikola@example.test", "192.0.2.1")
    accounts.by_email.assert_called_once_with("nikola@example.test")
    verifier.assert_called_once_with("private-hash", " Original password ")
    attempts.finish.assert_called_once_with("nikola@example.test", succeeded=True)
    assert asdict(result) == {
        "id": "9007199254740993",
        "role": "author",
        "auth_version": 7,
    }
    assert "private-hash" not in repr(accounts.by_email.return_value)


@pytest.mark.parametrize("known", [False, True])
def test_unknown_account_and_wrong_password_have_the_same_failure_and_protection(
    login, known
):
    service, accounts, attempts, verifier = login
    if not known:
        accounts.by_email.return_value = None
    verifier.return_value = False
    with pytest.raises(
        InvalidCredentials, match="^Imejl adresa ili lozinka nisu ispravni\\.$"
    ):
        service.authenticate("nikola@example.test", "wrong", client_ip="192.0.2.1")
    verifier.assert_called_once_with("private-hash" if known else None, "wrong")
    attempts.finish.assert_called_once_with("nikola@example.test", succeeded=False)


def test_a_dummy_password_match_cannot_authenticate_a_missing_account(login):
    service, accounts, attempts, _verifier = login
    accounts.by_email.return_value = None
    with pytest.raises(InvalidCredentials):
        service.authenticate("missing@example.test", "wrong", client_ip="192.0.2.1")
    attempts.finish.assert_called_once_with("missing@example.test", succeeded=False)


@pytest.mark.parametrize(
    ("email", "password", "ip", "field"),
    [
        (None, "password", "192.0.2.1", "email"),
        ("invalid", "password", "192.0.2.1", "email"),
        ("a" * 250 + "@example.test", "password", "192.0.2.1", "email"),
        ("a@example.test", "", "192.0.2.1", "password"),
        ("a@example.test", None, "192.0.2.1", "password"),
        ("a@example.test", "x" * 129, "192.0.2.1", "password"),
        ("a@example.test", "password", "client-header", "client_ip"),
        ("a@example.test", "password", None, "client_ip"),
    ],
)
def test_invalid_input_does_not_access_stores_or_hash(
    login, email, password, ip, field
):
    service, accounts, attempts, verifier = login
    with pytest.raises(ValidationError) as raised:
        service.authenticate(email, password, client_ip=ip)
    assert field in raised.value.fields
    accounts.by_email.assert_not_called()
    attempts.check.assert_not_called()
    verifier.assert_not_called()


@pytest.mark.parametrize("failure", [LoginThrottled(900), Unavailable("Unavailable")])
def test_early_block_or_redis_outage_prevents_sql_and_hashing(login, failure):
    service, accounts, attempts, verifier = login
    attempts.check.side_effect = failure
    with pytest.raises(type(failure)):
        service.authenticate("a@example.test", "password", client_ip="192.0.2.1")
    accounts.by_email.assert_not_called()
    verifier.assert_not_called()


@pytest.mark.parametrize("failure", [LoginThrottled(899), Unavailable("Unavailable")])
def test_final_block_check_or_redis_outage_prevents_success_even_after_a_password_match(
    login, failure
):
    service, _accounts, attempts, verifier = login
    attempts.finish.side_effect = failure
    with pytest.raises(type(failure)):
        service.authenticate("a@example.test", "password", client_ip="192.0.2.1")
    verifier.assert_called_once()


def test_sql_failure_is_not_counted_as_an_incorrect_password(login):
    service, accounts, attempts, verifier = login
    accounts.by_email.side_effect = Unavailable("Database unavailable")
    with pytest.raises(Unavailable):
        service.authenticate("a@example.test", "password", client_ip="192.0.2.1")
    attempts.finish.assert_not_called()
    verifier.assert_not_called()


def test_real_password_verifier_preserves_spaces_and_uses_one_dummy_hash(monkeypatch):
    verifier = PasswordVerifier()
    password_hash = hash_password(" Original password ")
    assert verifier.verify(password_hash, " Original password ")
    assert not verifier.verify(password_hash, "Original password")
    check = Mock(return_value=True)
    monkeypatch.setattr("backend.infra.security.passwords.check_password_hash", check)
    assert not verifier.verify(None, "first")
    assert not verifier.verify(None, "second")
    first, second = check.call_args_list
    assert first.args[0] == second.args[0]
    assert first.args[0].startswith("scrypt:")


@pytest.mark.parametrize("operation", ["check", "finish"])
def test_redis_failure_has_a_safe_message(operation):
    client = Mock()
    client.eval.side_effect = ConnectionError("private-connection-and-password")
    protection = RedisLoginAttempts(client, b"test-only-shared-secret-for-login-123")
    with pytest.raises(Unavailable) as raised:
        if operation == "check":
            protection.check("a@example.test", "192.0.2.1")
        else:
            protection.finish("a@example.test", succeeded=True)
    assert "private-connection" not in str(raised.value)


@pytest.mark.parametrize("response", [None, [], [0, 1], [1, 0], [3, 900]])
def test_unexpected_redis_response_fails_closed(response):
    client = Mock()
    client.eval.return_value = response
    protection = RedisLoginAttempts(client, b"test-only-shared-secret-for-login-123")
    with pytest.raises(Unavailable):
        protection.finish("a@example.test", succeeded=True)


@pytest.mark.parametrize("secret", [None, b"", b"short", "x" * 32])
def test_hmac_secret_is_explicit_and_not_disclosed(secret):
    with pytest.raises(
        ValueError, match="^Login HMAC secret must contain at least 32 bytes\\.$"
    ):
        RedisLoginAttempts(Mock(), secret)
