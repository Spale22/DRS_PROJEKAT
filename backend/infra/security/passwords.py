"""Password hashing shared by seed and identity use cases."""

from secrets import token_urlsafe
from typing import Optional

from werkzeug.security import check_password_hash, generate_password_hash


def hash_password(password: str) -> str:
    if not isinstance(password, str) or not password:
        raise ValueError("Password must not be empty.")
    return generate_password_hash(password, method="scrypt")


class PasswordVerifier:
    def __init__(self) -> None:
        # Build once per composed service, not on an unknown-account request.
        self._dummy_hash = hash_password(token_urlsafe(32))

    def verify(self, password_hash: Optional[str], password: str) -> bool:
        matches = check_password_hash(password_hash or self._dummy_hash, password)
        return password_hash is not None and matches
