"""Shared identity values without transport or persistence dependencies."""

from dataclasses import dataclass, replace
from datetime import date
from enum import Enum
import re
from typing import Mapping


class UserRole(str, Enum):
    FISHER = "fisher"
    AUTHOR = "author"
    ADMIN = "admin"


def normalize_email(email: str) -> str:
    """Use one case-insensitive identity for registration, login and seed."""
    if not isinstance(email, str) or not email.strip():
        raise ValueError("Email must not be empty.")
    return email.strip().lower()


PROFILE_LIMITS = {
    "first_name": 100,
    "last_name": 100,
    "gender": 32,
    "country": 100,
    "street": 150,
    "street_number": 20,
}
PROFILE_FIELDS = (*PROFILE_LIMITS, "email", "birth_date")


def clean_profile_fields(
    values: Mapping[str, object], today: date
) -> tuple[dict, dict[str, str]]:
    """Validate only the supplied profile fields, retaining field-level errors."""
    cleaned = {}
    errors = {}
    for key, value in values.items():
        if key in PROFILE_LIMITS:
            text = value.strip() if isinstance(value, str) else ""
            if not text:
                errors[key] = "Ovo polje je obavezno."
            elif len(text) > PROFILE_LIMITS[key]:
                errors[key] = f"Dozvoljeno je najviše {PROFILE_LIMITS[key]} znakova."
            else:
                cleaned[key] = text
        elif key == "email":
            try:
                email = normalize_email(value)
                if len(email) > 254 or not re.fullmatch(
                    r"[^@\s]+@[^@\s]+\.[^@\s]+", email
                ):
                    raise ValueError
                cleaned[key] = email
            except ValueError:
                errors[key] = "Unesite ispravnu imejl adresu."
        elif key == "birth_date":
            if type(value) is not date or not date(1000, 1, 1) <= value <= today:
                errors[key] = "Unesite datum rođenja od 01.01.1000. do danas."
            else:
                cleaned[key] = value
        else:
            errors[key] = "Ovo polje nije dozvoljeno."
    return cleaned, errors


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
        cleaned, errors = clean_profile_fields(
            {field: getattr(self, field) for field in PROFILE_FIELDS}, today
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
