"""Shared identity values without transport or persistence dependencies."""

from dataclasses import dataclass, replace
from datetime import date
from enum import Enum
import re


class UserRole(str, Enum):
    FISHER = "fisher"
    AUTHOR = "author"
    ADMIN = "admin"


def normalize_email(email: str) -> str:
    """Use one case-insensitive identity for registration, login and seed."""
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Email must not be empty.")
    return email.strip().lower()


class InvalidRegistration(ValueError):
    def __init__(self, fields: dict[str, str]) -> None:
        self.fields = fields
        super().__init__("Podaci za registraciju nisu ispravni.")


@dataclass(frozen=True, repr=False)
class RegistrationData:
    first_name: str
    last_name: str
    email: str
    birth_date: date
    gender: str
    country: str
    street: str
    street_number: str
    password: str

    def validated(self, today: date) -> "RegistrationData":
        errors: dict[str, str] = {}
        cleaned: dict[str, str] = {}
        for name, limit in (
            ("first_name", 100),
            ("last_name", 100),
            ("gender", 32),
            ("country", 100),
            ("street", 150),
            ("street_number", 20),
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                errors[name] = "Ovo polje je obavezno."
            elif len(value.strip()) > limit:
                errors[name] = f"Dozvoljeno je najviše {limit} znakova."
            else:
                cleaned[name] = value.strip()

        try:
            email = normalize_email(self.email)
            if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                raise ValueError
            cleaned["email"] = email
        except ValueError:
            errors["email"] = "Unesite ispravnu imejl adresu."

        if type(self.birth_date) is not date or self.birth_date > today:
            errors["birth_date"] = (
                "Unesite ispravan datum rođenja koji nije u budućnosti."
            )
        if (
            not isinstance(self.password, str)
            or not self.password.strip()
            or not 8 <= len(self.password) <= 128
        ):
            errors["password"] = "Lozinka mora imati od 8 do 128 znakova."
        if errors:
            raise InvalidRegistration(errors)
        return replace(self, **cleaned)
