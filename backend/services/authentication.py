"""Active sessions and current SQL identity, independent of JWT and HTTP."""

from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import time
from typing import Callable, Optional, Protocol

from backend.services.errors import ApplicationError
from backend.services.login import VerifiedLogin
from backend.services.realtime import EventPublisher, SESSION_REVOKED


ACCESS_SECONDS = 15 * 60
REFRESH_SECONDS = 7 * 24 * 60 * 60


class Unauthenticated(ApplicationError):
    def __init__(self) -> None:
        super().__init__("Prijava je potrebna ili sesija više nije važeća.")


class TokenExpired(Unauthenticated):
    def __init__(self) -> None:
        ApplicationError.__init__(self, "Token je istekao.")


@dataclass(frozen=True)
class CurrentUser:
    id: str
    role: str
    session_id: str = field(repr=False)
    auth_version: int


@dataclass(frozen=True, repr=False)
class UserIdentity:
    id: str
    role: str
    auth_version: int
    email: str
    first_name: str
    last_name: str


@dataclass(frozen=True)
class ActiveIdentity:
    user: CurrentUser
    account: UserIdentity


@dataclass(frozen=True)
class SessionRecord:
    user_id: str
    auth_version: int
    expires_at: int


@dataclass(frozen=True)
class SessionClaims:
    user_id: str
    session_id: str = field(repr=False)
    auth_version: int
    expires_at: int
    session_expires_at: int
    token_type: str


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str = field(repr=False)
    access_expires_at: int
    session_expires_at: int
    refresh_token: Optional[str] = field(default=None, repr=False)


@dataclass(frozen=True)
class SessionResult:
    identity: ActiveIdentity
    tokens: IssuedTokens = field(repr=False)


class IdentityAccounts(Protocol):
    def by_id(self, user_id: str) -> Optional[UserIdentity]: ...


class SessionStore(Protocol):
    def create(self, session_id: str, record: SessionRecord) -> None: ...

    def get(self, session_id: str) -> Optional[SessionRecord]: ...

    def revoke(self, session_id: str) -> None: ...


class TokenIssuer(Protocol):
    def issue(
        self,
        user: CurrentUser,
        *,
        session_expires_at: int,
        include_refresh: bool,
    ) -> IssuedTokens: ...


def _identity(account: UserIdentity, session_id: str) -> ActiveIdentity:
    if account.role not in ("fisher", "author", "admin"):
        raise Unauthenticated()
    return ActiveIdentity(
        CurrentUser(account.id, account.role, session_id, account.auth_version),
        account,
    )


class SessionService:
    def __init__(
        self,
        accounts: IdentityAccounts,
        sessions: SessionStore,
        tokens: TokenIssuer,
        publisher: EventPublisher,
        *,
        clock: Callable[[], float] = time,
        new_session_id: Callable[[], str] = lambda: token_urlsafe(32),
    ) -> None:
        self._accounts = accounts
        self._sessions = sessions
        self._tokens = tokens
        self._publisher = publisher
        self._clock = clock
        self._new_session_id = new_session_id

    def start(self, verified: VerifiedLogin) -> SessionResult:
        account = self._accounts.by_id(verified.id)
        # Never mint a newer auth_version from a previously checked password.
        if (
            account is None
            or account.id != verified.id
            or account.auth_version != verified.auth_version
        ):
            raise Unauthenticated()
        sid = self._new_session_id()
        active = _identity(account, sid)
        expires_at = int(self._clock()) + REFRESH_SECONDS
        tokens = self._tokens.issue(
            active.user, session_expires_at=expires_at, include_refresh=True
        )
        self._sessions.create(
            sid, SessionRecord(account.id, account.auth_version, expires_at)
        )
        return SessionResult(active, tokens)

    def resolve(
        self, claims: SessionClaims, *, refresh: bool = False
    ) -> ActiveIdentity:
        if claims.token_type != ("refresh" if refresh else "access"):
            raise Unauthenticated()
        if min(claims.expires_at, claims.session_expires_at) <= self._clock():
            raise TokenExpired()
        record = self._sessions.get(claims.session_id)
        expected = SessionRecord(
            claims.user_id, claims.auth_version, claims.session_expires_at
        )
        if record != expected or claims.expires_at > claims.session_expires_at:
            raise Unauthenticated()
        if refresh and claims.expires_at != claims.session_expires_at:
            raise Unauthenticated()
        account = self._accounts.by_id(claims.user_id)
        if (
            account is None
            or account.id != claims.user_id
            or account.auth_version != claims.auth_version
        ):
            raise Unauthenticated()
        return _identity(account, claims.session_id)

    def refresh(self, claims: SessionClaims) -> SessionResult:
        active = self.resolve(claims, refresh=True)
        tokens = self._tokens.issue(
            active.user,
            session_expires_at=claims.session_expires_at,
            include_refresh=False,
        )
        # Reading an active SID never renews it or recreates a revoked session.
        return SessionResult(active, tokens)

    def logout(self, claims: SessionClaims) -> None:
        active = self.resolve(claims, refresh=True)
        self._sessions.revoke(active.user.session_id)
        self._publisher.publish_event(
            SESSION_REVOKED, {"session_id": active.user.session_id}
        )
