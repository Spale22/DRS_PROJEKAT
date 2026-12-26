"""HTTP identity guards and the existing WebSocket authentication port."""

from functools import wraps
from ipaddress import ip_address, ip_network
from typing import Protocol

from flask import Blueprint, abort, current_app, g, jsonify, request
from marshmallow import Schema, fields

from backend.services.authentication import (
    ActiveIdentity,
    CurrentUser,
    IssuedTokens,
    SessionClaims,
    SessionService,
    Unauthenticated,
)
from backend.services.errors import Forbidden
from backend.services.login import LoginService
from backend.services.realtime import WebSocketIdentity


class AuthCookies(Protocol):
    def read(self, *, refresh: bool = False) -> SessionClaims: ...

    def write(self, response, tokens: IssuedTokens) -> None: ...

    def clear(self, response) -> None: ...


class Authentication:
    def __init__(self, sessions: SessionService, cookies: AuthCookies) -> None:
        self.sessions = sessions
        self.cookies = cookies

    def current(self) -> ActiveIdentity:
        if "active_identity" not in g:
            g.active_identity = self.sessions.resolve(self.cookies.read())
        return g.active_identity

    def authenticate(self):
        try:
            claims = self.cookies.read()
            active = self.sessions.resolve(claims)
        except (Unauthenticated, Forbidden):
            return None
        user = active.user
        return WebSocketIdentity(
            user.id, user.session_id, user.role, user.auth_version, claims.expires_at
        )

    def revalidate(self, identity: WebSocketIdentity):
        current = self.authenticate()
        if current is None or (
            current.user_id,
            current.session_id,
            current.auth_version,
            current.expires_at,
        ) != (
            identity.user_id,
            identity.session_id,
            identity.auth_version,
            identity.expires_at,
        ):
            return None
        return current


def get_active_user() -> CurrentUser:
    return current_app.extensions["authentication"].current().user


def require_role(*roles: str):
    if not roles or any(role not in ("fisher", "author", "admin") for role in roles):
        raise ValueError("Specify at least one supported role.")

    def decorate(view):
        @wraps(view)
        def guarded(*args, **kwargs):
            if get_active_user().role not in roles:
                raise Forbidden("Nemate dozvolu za ovu radnju.")
            return view(*args, **kwargs)

        return guarded

    return decorate


class LoginSchema(Schema):
    email = fields.String(required=True)
    password = fields.String(required=True)


def _client_ip(trusted_proxy_cidrs: tuple[str, ...]) -> str:
    try:
        peer = ip_address(request.remote_addr or "")
        if getattr(peer, "ipv4_mapped", None) is not None:
            peer = peer.ipv4_mapped
        if any(
            peer in ip_network(value, strict=False) for value in trusted_proxy_cidrs
        ):
            forwarded = request.headers.get("X-Forwarded-For")
            if forwarded is not None:
                return str(ip_address(forwarded.strip()))
        return str(peer)
    except ValueError:
        abort(400)


def _public_identity(active: ActiveIdentity) -> dict:
    account = active.account
    return {
        "id": account.id,
        "email": account.email,
        "first_name": account.first_name,
        "last_name": account.last_name,
        "role": account.role,
    }


def authentication_blueprint(
    login: LoginService,
    authentication: Authentication,
    allowed_origins: tuple[str, ...],
    trusted_proxy_cidrs: tuple[str, ...],
) -> Blueprint:
    blueprint = Blueprint("authentication", __name__)

    def check_origin():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.post("/auth/login")
    def sign_in():
        check_origin()
        if request.mimetype != "application/json":
            abort(415)
        payload = LoginSchema().load(request.get_json())
        verified = login.authenticate(
            **payload, client_ip=_client_ip(trusted_proxy_cidrs)
        )
        result = authentication.sessions.start(verified)
        response = jsonify(user=_public_identity(result.identity))
        authentication.cookies.write(response, result.tokens)
        return response

    @blueprint.post("/auth/refresh")
    def refresh():
        check_origin()
        result = authentication.sessions.refresh(
            authentication.cookies.read(refresh=True)
        )
        response = jsonify(user=_public_identity(result.identity))
        authentication.cookies.write(response, result.tokens)
        return response

    @blueprint.post("/auth/logout")
    def sign_out():
        check_origin()
        authentication.sessions.logout(authentication.cookies.read(refresh=True))
        response = current_app.response_class(status=204)
        authentication.cookies.clear(response)
        return response

    return blueprint
