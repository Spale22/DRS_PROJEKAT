"""Shared identity values without transport or persistence dependencies."""

from enum import Enum


class UserRole(str, Enum):
    FISHER = "fisher"
    AUTHOR = "author"
    ADMIN = "admin"


def normalize_email(email: str) -> str:
    """Use one case-insensitive identity for registration, login and seed."""
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Email must not be empty.")
    return email.strip().lower()
