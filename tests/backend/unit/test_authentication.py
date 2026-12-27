from dataclasses import replace
import json
from unittest.mock import Mock

import pytest

from backend.bootstrap.config import AuthSettings
from backend.infra.redis.sessions import RedisSessionStore
from backend.services.authentication import (
    REFRESH_SECONDS,
    CurrentUser,
    IssuedTokens,
    SessionClaims,
    SessionRecord,
    SessionService,
    TokenExpired,
    Unauthenticated,
    UserIdentity,
)
from backend.services.errors import Unavailable
from backend.services.login import VerifiedLogin


SID = "a" * 43
ACCOUNT = UserIdentity("42", "fisher", 1, "user@example.test", "Ime", "Prezime")
CLAIMS = SessionClaims("42", SID, 1, 1500, 2000, "access")


@pytest.mark.parametrize("value", [1, "01", "0", "+1", "１２", str(2**64)])
def test_session_store_rejects_invalid_cached_user_ids(value):
    redis = Mock()
    redis.get.return_value = json.dumps(
        {"user_id": value, "auth_version": 1, "expires_at": 2000}
    ).encode()
    with pytest.raises(Unavailable):
        RedisSessionStore(redis).get(SID)


@pytest.fixture
def service():
    accounts, store, issuer, publisher = Mock(), Mock(), Mock(), Mock()
    accounts.by_id.return_value = ACCOUNT
    store.get.return_value = SessionRecord("42", 1, 2000)
    issuer.issue.return_value = IssuedTokens(
        "private-access", 1500, 2000, "private-refresh"
    )
    return SessionService(
        accounts,
        store,
        issuer,
        publisher,
        clock=lambda: 1000,
        new_session_id=lambda: SID,
    )


def test_login_rereads_version_and_current_role_before_creating_session(service):
    service._accounts.by_id.return_value = replace(ACCOUNT, role="author")
    result = service.start(VerifiedLogin("42", "fisher", 1))
    assert result.identity.user == CurrentUser("42", "author", SID, 1)
    service._sessions.create.assert_called_once_with(
        SID, SessionRecord("42", 1, 1000 + REFRESH_SECONDS)
    )
    service._tokens.issue.assert_called_once_with(
        result.identity.user, session_expires_at=605800, include_refresh=True
    )
    assert "private-access" not in repr(result) and SID not in repr(result)


@pytest.mark.parametrize(
    "account",
    [
        None,
        replace(ACCOUNT, auth_version=2),
        replace(ACCOUNT, id="43"),
        replace(ACCOUNT, role="invalid"),
    ],
)
def test_stale_credential_snapshot_cannot_create_or_upgrade_session(service, account):
    service._accounts.by_id.return_value = account
    with pytest.raises(Unauthenticated):
        service.start(VerifiedLogin("42", "fisher", 1))
    service._tokens.issue.assert_not_called()
    service._sessions.create.assert_not_called()


@pytest.mark.parametrize(
    "record",
    [
        None,
        SessionRecord("43", 1, 2000),
        SessionRecord("42", 2, 2000),
        SessionRecord("42", 1, 2001),
    ],
)
def test_resolve_requires_matching_active_sid(service, record):
    service._sessions.get.return_value = record
    with pytest.raises(Unauthenticated):
        service.resolve(CLAIMS)
    service._accounts.by_id.assert_not_called()


@pytest.mark.parametrize("changes", [{"expires_at": 1000}, {"session_expires_at": 999}])
def test_expired_tokens_fail_before_dependencies(service, changes):
    with pytest.raises(TokenExpired):
        service.resolve(replace(CLAIMS, **changes))
    service._sessions.get.assert_not_called()


@pytest.mark.parametrize("changes", [{"token_type": "refresh"}, {"expires_at": 2001}])
def test_invalid_access_claims_fail(service, changes):
    with pytest.raises(Unauthenticated):
        service.resolve(replace(CLAIMS, **changes))


@pytest.mark.parametrize(
    "account",
    [
        None,
        replace(ACCOUNT, auth_version=2),
        replace(ACCOUNT, id="43"),
        replace(ACCOUNT, role="invalid"),
    ],
)
def test_resolve_reads_live_sql_identity(service, account):
    service._accounts.by_id.return_value = account
    with pytest.raises(Unauthenticated):
        service.resolve(CLAIMS)


def test_refresh_uses_fixed_deadline_current_role_and_never_writes_sid(service):
    service._accounts.by_id.return_value = replace(ACCOUNT, role="admin")
    result = service.refresh(replace(CLAIMS, token_type="refresh", expires_at=2000))
    assert result.identity.user.role == "admin"
    service._tokens.issue.assert_called_once_with(
        result.identity.user, session_expires_at=2000, include_refresh=False
    )
    service._sessions.create.assert_not_called()
    service._sessions.revoke.assert_not_called()


def test_refresh_rejects_an_access_token_or_different_refresh_deadline(service):
    for claims in (CLAIMS, replace(CLAIMS, token_type="refresh")):
        with pytest.raises(Unauthenticated):
            service.refresh(claims)
    service._tokens.issue.assert_not_called()


def test_logout_deletes_only_current_sid_before_publishing_and_tolerates_no_subscribers(
    service,
):
    calls = []
    service._sessions.revoke.side_effect = lambda sid: calls.append(("delete", sid))
    service._publisher.publish_event.side_effect = lambda kind, data: (
        calls.append((kind, data)) or False
    )
    service.logout(replace(CLAIMS, token_type="refresh", expires_at=2000))
    assert calls == [("delete", SID), ("session.revoked", {"session_id": SID})]


def test_failed_revocation_does_not_publish_success(service):
    service._sessions.revoke.side_effect = Unavailable("unavailable")
    with pytest.raises(Unavailable):
        service.logout(replace(CLAIMS, token_type="refresh", expires_at=2000))
    service._publisher.publish_event.assert_not_called()


@pytest.mark.parametrize("secret", ["", " ", "short", "x" * 31, None])
def test_signing_secret_is_required_without_random_fallback(secret):
    with pytest.raises(ValueError, match="32 bytes"):
        AuthSettings(secret)


def test_auth_settings_from_environment_validate_and_hide_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "private-test-secret-value-32-bytes-long")
    monkeypatch.setenv("JWT_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_TRUSTED_PROXY_CIDRS", "127.0.0.1/32, ::1/128")
    settings = AuthSettings.from_env()
    assert settings.cookie_secure and settings.trusted_proxy_cidrs == (
        "127.0.0.1/32",
        "::1/128",
    )
    assert settings.secret_key not in repr(settings)
    monkeypatch.delenv("JWT_SECRET_KEY")
    with pytest.raises(ValueError):
        AuthSettings.from_env()


@pytest.mark.parametrize(
    "name,value",
    [
        ("JWT_COOKIE_SECURE", "yes"),
        ("AUTH_TRUSTED_PROXY_CIDRS", "trusted.example.test"),
    ],
)
def test_bad_auth_configuration_is_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        AuthSettings.from_env()


def test_api_requires_secret_but_common_worker_seed_settings_do_not(
    monkeypatch, app_factory
):
    from backend.bootstrap.config import Settings

    monkeypatch.setattr(
        "backend.bootstrap.config.load_dotenv", lambda *_args, **_kwargs: None
    )
    monkeypatch.delenv("JWT_SECRET_KEY")
    monkeypatch.setenv(
        "DATABASE_URL", "mysql+mysqlconnector://test@localhost/fishing_test"
    )
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    settings = Settings.from_env()
    assert settings.auth is None
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        app_factory(settings=settings)
