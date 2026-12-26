"""Private profile use cases and transaction-scoped identity checks."""

from dataclasses import dataclass
from datetime import date, datetime
import re
from typing import Callable, Mapping, Protocol

from backend.domain.users import normalize_email
from backend.services.authentication import CurrentUser
from backend.services.errors import ValidationError
from backend.services.ranking_cache import RankingChange
from backend.services.unit_of_work import UnitOfWork


PROFILE_LIMITS = {
    "first_name": 100,
    "last_name": 100,
    "gender": 32,
    "country": 100,
    "street": 150,
    "street_number": 20,
}
PROFILE_FIELDS = {*PROFILE_LIMITS, "email", "birth_date"}


@dataclass(frozen=True)
class Profile:
    id: str
    email: str
    first_name: str
    last_name: str
    birth_date: date
    gender: str
    country: str
    street: str
    street_number: str
    role: str
    created_at: datetime


def validate_changes(changes: Mapping[str, object], today: date) -> dict:
    errors = {
        key: "Ovo polje nije dozvoljeno." for key in changes.keys() - PROFILE_FIELDS
    }
    if not changes:
        errors["_schema"] = "Pošaljite najmanje jedno polje za izmenu."
    cleaned = {}
    for key, value in changes.items():
        if key in PROFILE_LIMITS:
            if not isinstance(value, str) or not value.strip():
                errors[key] = "Ovo polje je obavezno."
            elif len(value.strip()) > PROFILE_LIMITS[key]:
                errors[key] = f"Dozvoljeno je najviše {PROFILE_LIMITS[key]} znakova."
            else:
                cleaned[key] = value.strip()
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
            if type(value) is not date or value > today:
                errors[key] = "Unesite ispravan datum rođenja koji nije u budućnosti."
            else:
                cleaned[key] = value
    if errors:
        raise ValidationError("Podaci profila nisu ispravni.", errors)
    return cleaned


class ProfileUsers(Protocol):
    def read(self, actor: CurrentUser, *, lock: bool = False) -> Profile: ...

    def update(self, actor: CurrentUser, changes: dict) -> Profile: ...


class ProfileUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileUsers: ...


class ProfileService:
    def __init__(
        self,
        uow_factory: Callable[[], ProfileUnitOfWork],
        invalidate: Callable[[RankingChange], bool],
        *,
        today: Callable[[], date] = date.today,
    ):
        self._uow_factory = uow_factory
        self._invalidate = invalidate
        self._today = today

    def read(self, actor: CurrentUser) -> Profile:
        with self._uow_factory() as uow:
            return uow.users.read(actor)

    def update(self, actor: CurrentUser, changes: Mapping[str, object]) -> Profile:
        cleaned = validate_changes(changes, self._today())
        with self._uow_factory() as uow:
            before = uow.users.read(actor, lock=True)
            profile = uow.users.update(actor, cleaned)
            uow.commit()
        if profile.role == "author" and (before.first_name, before.last_name) != (
            profile.first_name,
            profile.last_name,
        ):
            self._invalidate(RankingChange.AUTHOR_PROFILE)
        return profile
