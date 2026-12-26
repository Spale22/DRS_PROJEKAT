from dataclasses import asdict
from time import time

from flask import jsonify
from flask_jwt_extended import decode_token
import jwt
import pytest
from werkzeug.exceptions import BadRequest

from backend.api.authentication import _client_ip, require_role
from backend.bootstrap.config import AuthSettings, RedisSettings, Settings, database_url
from backend.infra.security.jwt import JwtCookies
from backend.services.authentication import CurrentUser


SECRET = "test-only-jwt-signing-key-at-least-32-bytes"


@pytest.fixture
def jwt_app(app_factory):
    app = app_factory()
    cookies = JwtCookies()

    @app.get("/jwt-probe")
    def probe():
        return jsonify(asdict(cookies.read()))

    return app


def signed_claims(app, **changes):
    with app.app_context():
        tokens = JwtCookies().issue(
            CurrentUser("42", "fisher", "a" * 43, 1),
            session_expires_at=int(time()) + 3600,
            include_refresh=True,
        )
        claims = decode_token(tokens.access_token)
    return {**claims, **changes}


@pytest.mark.parametrize(
    "changes",
    [
        {"sub": "01"},
        {"sub": "0"},
        {"sub": str(2**64)},
        {"sub": 42},
        {"sid": "invalid"},
        {"sid": None},
        {"auth_version": True},
        {"auth_version": 0},
        {"auth_version": "1"},
        {"session_exp": None},
        {"session_exp": 1},
        {"exp": True},
        {"type": "refresh"},
    ],
)
def test_signed_but_invalid_identity_claims_are_rejected(jwt_app, changes):
    client = jwt_app.test_client()
    client.set_cookie(
        "access_token_cookie",
        jwt.encode(signed_claims(jwt_app, **changes), SECRET, algorithm="HS256"),
    )
    response = client.get("/jwt-probe")
    assert response.status_code == 401 and "sid" not in response.json["error"]


def test_invalid_expired_or_forged_signature_is_safe_401(jwt_app, caplog):
    client = jwt_app.test_client()
    claims = signed_claims(jwt_app)
    values = [
        "malformed-token",
        jwt.encode(claims, "wrong-signing-key-32-bytes-long-value", algorithm="HS256"),
        jwt.encode(claims, "", algorithm="none"),
        jwt.encode({**claims, "exp": int(time()) - 1}, SECRET, algorithm="HS256"),
    ]
    for token in values:
        client.set_cookie("access_token_cookie", token)
        response = client.get("/jwt-probe")
        assert response.status_code == 401
        assert (
            token not in response.text + caplog.text
            and SECRET not in response.text + caplog.text
        )
    assert response.json["error"]["code"] == "token_expired"


def test_secure_setting_applies_to_all_four_cookies(app_factory):
    app = app_factory(
        settings=Settings(
            database_url("mysql+mysqlconnector://test@localhost/fishing_test"),
            RedisSettings("redis://unused:6379/0"),
            auth=AuthSettings(SECRET, cookie_secure=True),
        )
    )

    @app.get("/issue-probe")
    def issue():
        cookies = JwtCookies()
        tokens = cookies.issue(
            CurrentUser("42", "fisher", "a" * 43, 1),
            session_expires_at=int(time()) + 3600,
            include_refresh=True,
        )
        response = jsonify(ok=True)
        cookies.write(response, tokens)
        return response

    headers = app.test_client().get("/issue-probe").headers.getlist("Set-Cookie")
    assert len(headers) == 4 and all("Secure" in cookie for cookie in headers)


@pytest.mark.parametrize(
    "peer,forwarded,trusted,expected",
    [
        ("192.0.2.1", "203.0.113.7", (), "192.0.2.1"),
        ("192.0.2.1", "203.0.113.7", ("127.0.0.1/32",), "192.0.2.1"),
        ("127.0.0.1", "203.0.113.7", ("127.0.0.1/32",), "203.0.113.7"),
        ("::ffff:127.0.0.1", "203.0.113.7", ("127.0.0.1/32",), "203.0.113.7"),
        ("::1", "2001:db8::1", ("::1/128",), "2001:db8::1"),
        ("127.0.0.1", None, ("127.0.0.1/32",), "127.0.0.1"),
    ],
)
def test_forwarded_ip_only_from_explicitly_trusted_peer(
    jwt_app, peer, forwarded, trusted, expected
):
    with jwt_app.test_request_context(
        environ_overrides={"REMOTE_ADDR": peer},
        headers={"X-Forwarded-For": forwarded} if forwarded else {},
    ):
        assert _client_ip(trusted) == expected


@pytest.mark.parametrize(
    "forwarded", ["unknown", "203.0.113.7, 192.0.2.1", "", "http://example.test"]
)
def test_trusted_proxy_must_overwrite_header_with_one_valid_ip(jwt_app, forwarded):
    with jwt_app.test_request_context(
        environ_overrides={"REMOTE_ADDR": "127.0.0.1"},
        headers={"X-Forwarded-For": forwarded},
    ):
        with pytest.raises(BadRequest):
            _client_ip(("127.0.0.1/32",))


@pytest.mark.parametrize("roles", [(), ("superuser",), ("admin", "unknown")])
def test_role_guard_requires_explicit_supported_roles(roles):
    with pytest.raises(ValueError):
        require_role(*roles)
