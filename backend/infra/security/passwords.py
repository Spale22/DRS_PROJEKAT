"""Password hashing shared by seed and identity use cases."""

from werkzeug.security import generate_password_hash


def hash_password(password: str) -> str:
    if not isinstance(password, str) or not password:
        raise ValueError("Password must not be empty.")
    return generate_password_hash(password, method="scrypt")
