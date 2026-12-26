"""Cookie-only JWT transport; session authority remains in SQL and Redis."""

import re
from time import time

from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt,
    set_access_cookies,
    set_refresh_cookies,
    unset_jwt_cookies,
    verify_jwt_in_request,
)
from flask_jwt_extended.exceptions import CSRFError, JWTExtendedException
from jwt import ExpiredSignatureError, PyJWTError

from backend.services.authentication import (
    ACCESS_SECONDS,
    CurrentUser,
    IssuedTokens,
    SessionClaims,
    TokenExpired,
    Unauthenticated,
)
from backend.services.errors import Forbidden


class JwtCookies:
    def issue(
        self, user: CurrentUser, *, session_expires_at: int, include_refresh: bool
    ) -> IssuedTokens:
        expires_at = min(int(time()) + ACCESS_SECONDS, session_expires_at)
        if expires_at <= time():
            raise TokenExpired()
        claims = {
            "sid": user.session_id,
            "auth_version": user.auth_version,
            "session_exp": session_expires_at,
        }
        access = create_access_token(
            identity=user.id, additional_claims={**claims, "exp": expires_at}
        )
        refresh = None
        if include_refresh:
            refresh = create_refresh_token(
                identity=user.id,
                additional_claims={**claims, "exp": session_expires_at},
            )
        return IssuedTokens(access, expires_at, session_expires_at, refresh)

    def read(self, *, refresh: bool = False) -> SessionClaims:
        try:
            verify_jwt_in_request(
                refresh=refresh, locations=["cookies"], skip_revocation_check=True
            )
            claims = get_jwt()
        except CSRFError:
            raise Forbidden("CSRF provera nije uspela.") from None
        except ExpiredSignatureError:
            raise TokenExpired() from None
        except (JWTExtendedException, PyJWTError):
            raise Unauthenticated() from None
        uid, sid = claims.get("sub"), claims.get("sid")
        version, expires, deadline = (
            claims.get("auth_version"),
            claims.get("exp"),
            claims.get("session_exp"),
        )
        if (
            not isinstance(uid, str)
            or not re.fullmatch(r"[1-9][0-9]{0,19}", uid)
            or int(uid) > 2**64 - 1
            or not isinstance(sid, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", sid)
            or any(
                type(value) is not int or value <= 0
                for value in (version, expires, deadline)
            )
            or expires > deadline
            or (refresh and expires != deadline)
        ):
            raise Unauthenticated()
        return SessionClaims(uid, sid, version, expires, deadline, claims["type"])

    def write(self, response, tokens: IssuedTokens) -> None:
        set_access_cookies(
            response,
            tokens.access_token,
            max_age=max(0, tokens.access_expires_at - int(time())),
        )
        if tokens.refresh_token is not None:
            set_refresh_cookies(
                response,
                tokens.refresh_token,
                max_age=max(0, tokens.session_expires_at - int(time())),
            )

    def clear(self, response) -> None:
        unset_jwt_cookies(response)
