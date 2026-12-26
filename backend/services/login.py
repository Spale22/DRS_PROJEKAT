"""Credential checks; session creation and HTTP transport are separate steps."""

from dataclasses import dataclass, field
from ipaddress import ip_address
import re
from typing import Callable, Optional, Protocol

from backend.domain.users import normalize_email
from backend.services.errors import ApplicationError, ValidationError


FAILURE_LIMIT = 3
FAILURE_WINDOW_SECONDS = 15 * 60
BLOCK_SECONDS = 15 * 60
IP_LIMIT = 30
IP_WINDOW_SECONDS = 60


class InvalidCredentials(ApplicationError):
    def __init__(self) -> None:
        super().__init__("Imejl adresa ili lozinka nisu ispravni.")


class LoginThrottled(ApplicationError):
    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__("Prijava je privremeno ograničena. Pokušajte ponovo kasnije.")


@dataclass(frozen=True)
class LoginAccount:
    id: str
    role: str
    auth_version: int
    password_hash: str = field(repr=False)


@dataclass(frozen=True)
class VerifiedLogin:
    """A credential snapshot, not an active session or an authorization grant."""

    id: str
    role: str
    auth_version: int


class LoginAccounts(Protocol):
    def by_email(self, email: str) -> Optional[LoginAccount]: ...


class LoginAttempts(Protocol):
    def check(self, email: str, client_ip: str) -> None: ...

    def finish(self, email: str, *, succeeded: bool) -> None: ...


class LoginService:
    def __init__(
        self,
        accounts: LoginAccounts,
        attempts: LoginAttempts,
        verify_password: Callable[[Optional[str], str], bool],
    ) -> None:
        self._accounts = accounts
        self._attempts = attempts
        self._verify_password = verify_password

    def authenticate(
        self, email: str, password: str, *, client_ip: str
    ) -> VerifiedLogin:
        errors = {}
        try:
            email = normalize_email(email)
            if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError
        except ValueError:
            errors["email"] = "Unesite ispravnu imejl adresu."
        # Short wrong passwords still count as failures. Never trim a password.
        if not isinstance(password, str) or not 1 <= len(password) <= 128:
            errors["password"] = "Unesite lozinku od najviše 128 znakova."
        try:
            if not isinstance(client_ip, str) or "%" in client_ip:
                raise ValueError
            address = ip_address(client_ip)
            client_ip = str(getattr(address, "ipv4_mapped", None) or address)
        except ValueError:
            errors["client_ip"] = "IP adresa zahteva nije ispravna."
        if errors:
            raise ValidationError("Podaci za prijavu nisu ispravni.", errors)

        self._attempts.check(email, client_ip)
        account = self._accounts.by_email(email)
        matches = self._verify_password(
            account.password_hash if account else None, password
        )
        succeeded = account is not None and matches
        # A concurrent third failure may have blocked this account during hashing.
        self._attempts.finish(email, succeeded=succeeded)
        if not succeeded:
            raise InvalidCredentials()
        assert account is not None
        return VerifiedLogin(account.id, account.role, account.auth_version)
