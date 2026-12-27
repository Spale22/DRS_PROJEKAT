"""Catch diary validation, ownership rules and transactional use cases."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Callable, Mapping, Protocol

from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.catch_queries import CatchRecord
from backend.services.errors import Forbidden, NotFound, Unavailable, ValidationError
from backend.services.fishing_config import (
    CATCH_FIELDS,
    CATCH_FIRST_PAGE,
    CATCH_MAX_PAGE,
    CATCH_MAX_PAGE_SIZE,
    CATCH_MEASUREMENTS,
    CATCH_MEASUREMENT_TEXT_LIMIT,
    CATCH_MIN_DATE,
    CATCH_PAGE_SIZE,
    CATCH_READ_ROLES,
    CATCH_WRITE_ROLES,
)
from backend.services.locations import ImagePayload
from backend.services.profile import ProfileUsers
from backend.services.realtime import CATCH_CREATED, EventPublisher
from backend.services.resource_ids import ResourceId, parse_resource_id
from backend.services.unit_of_work import UnitOfWork


@dataclass(frozen=True)
class CatchPage:
    items: tuple[CatchRecord, ...]
    page: int
    page_size: int
    total: int


class CatchRepository(Protocol):
    def require_location(self, location_id: int, *, lock: bool = False) -> None: ...
    def require_species(self, species_id: int) -> None: ...
    def list_by_location(
        self, location_id: int, page: int, page_size: int
    ) -> CatchPage: ...
    def list_by_user(self, user_id: int, page: int, page_size: int) -> CatchPage: ...
    def record(self, location_id: int) -> CatchRecord | None: ...
    def read_owner(self, catch_id: int) -> str | None: ...
    def lock_owner(self, catch_id: int) -> str | None: ...
    def create(
        self, location_id: int, user_id: int, fields: dict, image: ImagePayload | None
    ) -> CatchRecord: ...
    def update(
        self,
        catch_id: int,
        fields: dict,
        image: ImagePayload | None,
        remove_image: bool,
    ) -> CatchRecord: ...
    def delete(self, catch_id: int) -> None: ...
    def read_image(self, catch_id: int) -> ImagePayload | None: ...


class CatchUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileUsers: ...
    @property
    def catches(self) -> CatchRepository: ...


def _measurement(field: str, value: object) -> Decimal:
    quantum, maximum = CATCH_MEASUREMENTS[field]
    if type(value) not in (int, float, Decimal):
        raise ValueError
    try:
        raw = str(value)
        if len(raw) > CATCH_MEASUREMENT_TEXT_LIMIT:
            raise ValueError
        amount = Decimal(raw)
        if not amount.is_finite() or not quantum <= amount <= maximum:
            raise ValueError
        exact = amount.quantize(quantum)
        if exact != amount:
            raise ValueError
    except (InvalidOperation, OverflowError):
        raise ValueError from None
    return exact


def _caught_on(value: object) -> date:
    if type(value) is date:
        result = value
    elif type(value) is str:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
    else:
        raise ValueError
    if result < CATCH_MIN_DATE:
        raise ValueError
    return result


def validate_catch_fields(
    values: Mapping[str, object],
    *,
    partial: bool = False,
) -> tuple[dict, bool]:
    if not isinstance(values, Mapping):
        raise ValidationError(
            "Podaci ulova nisu ispravni.", {"_schema": "Očekuje se JSON objekat."}
        )
    allowed = CATCH_FIELDS | {"remove_image"} if partial else CATCH_FIELDS
    errors = {key: "Ovo polje nije dozvoljeno." for key in values.keys() - allowed}
    if not partial:
        errors.update(
            {key: "Ovo polje je obavezno." for key in CATCH_FIELDS - values.keys()}
        )
    cleaned = {}
    for key in CATCH_FIELDS & values.keys():
        value = values[key]
        try:
            if key == "species_id":
                cleaned[key] = parse_resource_id(value, key)
            elif key == "caught_on":
                cleaned[key] = _caught_on(value)
            else:
                cleaned[key] = _measurement(key, value)
        except ValidationError as error:
            errors.update(error.fields)
        except (ValueError, TypeError, OverflowError):
            if key == "caught_on":
                errors[key] = "Unesite ispravan datum u formatu YYYY-MM-DD."
            else:
                quantum, maximum = CATCH_MEASUREMENTS[key]
                errors[key] = (
                    f"Unesite pozitivan broj od {quantum} do {maximum}, bez dodatnih decimala."
                )
    remove_image = values.get("remove_image", False) if partial else False
    if type(remove_image) is not bool:
        errors["remove_image"] = "Očekuje se true ili false."
    if errors:
        raise ValidationError("Podaci ulova nisu ispravni.", errors)
    return cleaned, remove_image


def validate_catch_page(page: int, page_size: int) -> None:
    errors = {}
    if type(page) is not int or not 1 <= page <= CATCH_MAX_PAGE:
        errors["page"] = "Stranica mora biti pozitivan ceo broj u dozvoljenom opsegu."
    if type(page_size) is not int or not 1 <= page_size <= CATCH_MAX_PAGE_SIZE:
        errors["page_size"] = (
            f"Veličina stranice mora biti od 1 do {CATCH_MAX_PAGE_SIZE}."
        )
    if errors:
        raise ValidationError("Paginacija nije ispravna.", errors)


def _resource_id(value: ResourceId, field: str, message: str) -> int:
    try:
        return parse_resource_id(value, field)
    except ValidationError:
        raise NotFound(message) from None


class CatchService:
    def __init__(
        self,
        uow_factory: Callable[[], CatchUnitOfWork],
        *,
        process_image: Callable[[bytes], ImagePayload],
        publisher: EventPublisher,
    ) -> None:
        self._uow_factory = uow_factory
        self._process_image = process_image
        self._publisher = publisher

    @staticmethod
    def _require_role(actor: CurrentUser, *, write: bool = False) -> None:
        if actor.role not in (CATCH_WRITE_ROLES if write else CATCH_READ_ROLES):
            raise Forbidden("Nemate dozvolu za ovu radnju.")

    @staticmethod
    def _active_user(
        uow: CatchUnitOfWork, actor: CurrentUser, *, lock: bool = False
    ) -> int:
        profile = uow.users.read(actor, lock=lock)
        if profile.id != actor.id or profile.role != actor.role:
            raise Unauthenticated()
        try:
            return parse_resource_id(actor.id, "user_id")
        except ValidationError:
            raise Unauthenticated() from None

    @staticmethod
    def _location_id(location_id: ResourceId) -> int:
        return _resource_id(location_id, "location_id", "Lokacija nije pronađena.")

    @staticmethod
    def _catch_id(catch_id: ResourceId) -> int:
        return _resource_id(catch_id, "catch_id", "Ulov nije pronađen.")

    @staticmethod
    def _require_owner(
        uow: CatchUnitOfWork, catch_id: int, actor: CurrentUser, *, lock: bool = True
    ) -> None:
        owner = (
            uow.catches.lock_owner(catch_id)
            if lock
            else uow.catches.read_owner(catch_id)
        )
        if owner != actor.id:
            raise Forbidden("Možete menjati ili brisati samo svoje ulove.")

    def list_location(
        self,
        actor: CurrentUser,
        location_id: ResourceId,
        *,
        page: int = CATCH_FIRST_PAGE,
        page_size: int = CATCH_PAGE_SIZE,
    ) -> CatchPage:
        self._require_role(actor)
        validate_catch_page(page, page_size)
        location_id = self._location_id(location_id)
        with self._uow_factory() as uow:
            self._active_user(uow, actor)
            uow.catches.require_location(location_id)
            return uow.catches.list_by_location(location_id, page, page_size)

    def list_mine(
        self,
        actor: CurrentUser,
        *,
        page: int = CATCH_FIRST_PAGE,
        page_size: int = CATCH_PAGE_SIZE,
    ) -> CatchPage:
        self._require_role(actor, write=True)
        validate_catch_page(page, page_size)
        with self._uow_factory() as uow:
            user_id = self._active_user(uow, actor)
            return uow.catches.list_by_user(user_id, page, page_size)

    def record(self, actor: CurrentUser, location_id: ResourceId) -> CatchRecord | None:
        self._require_role(actor)
        location_id = self._location_id(location_id)
        with self._uow_factory() as uow:
            self._active_user(uow, actor)
            uow.catches.require_location(location_id)
            return uow.catches.record(location_id)

    def create(
        self,
        actor: CurrentUser,
        location_id: ResourceId,
        values: Mapping[str, object],
        image_content: bytes | None = None,
    ) -> CatchRecord:
        self._require_role(actor, write=True)
        location_id = self._location_id(location_id)
        fields, _ = validate_catch_fields(values)
        image = None if image_content is None else self._process_image(image_content)
        with self._uow_factory() as uow:
            user_id = self._active_user(uow, actor, lock=True)
            uow.catches.require_location(location_id, lock=True)
            uow.catches.require_species(fields["species_id"])
            catch = uow.catches.create(location_id, user_id, fields, image)
            uow.commit()
        # The existing publisher handles unavailable Redis as a best-effort result.
        try:
            self._publisher.publish_event(
                CATCH_CREATED,
                {"location_id": catch.location_id, "catch_id": catch.id},
            )
        except Unavailable:
            pass
        return catch

    def update(
        self,
        actor: CurrentUser,
        catch_id: ResourceId,
        values: Mapping[str, object],
        image_content: bytes | None = None,
    ) -> CatchRecord:
        self._require_role(actor, write=True)
        catch_id = self._catch_id(catch_id)
        fields, remove_image = validate_catch_fields(values, partial=True)
        if remove_image and image_content is not None:
            raise ValidationError(
                "Slika nije ispravna.",
                {"image": "Izaberite zamenu ili uklanjanje slike, ne oba."},
            )
        if not fields and not remove_image and image_content is None:
            raise ValidationError(
                "Pošaljite najmanje jednu izmenu.", {"_schema": "Nema izmena."}
            )
        image = None
        if image_content is not None:
            with self._uow_factory() as uow:
                self._active_user(uow, actor)
                self._require_owner(uow, catch_id, actor, lock=False)
            image = self._process_image(image_content)
        with self._uow_factory() as uow:
            self._active_user(uow, actor, lock=True)
            self._require_owner(uow, catch_id, actor)
            if "species_id" in fields:
                uow.catches.require_species(fields["species_id"])
            catch = uow.catches.update(catch_id, fields, image, remove_image)
            uow.commit()
        return catch

    def delete(self, actor: CurrentUser, catch_id: ResourceId) -> None:
        self._require_role(actor, write=True)
        catch_id = self._catch_id(catch_id)
        with self._uow_factory() as uow:
            self._active_user(uow, actor, lock=True)
            self._require_owner(uow, catch_id, actor)
            uow.catches.delete(catch_id)
            uow.commit()

    def read_image(self, actor: CurrentUser, catch_id: ResourceId) -> ImagePayload:
        self._require_role(actor)
        catch_id = self._catch_id(catch_id)
        with self._uow_factory() as uow:
            self._active_user(uow, actor)
            image = uow.catches.read_image(catch_id)
            if image is None:
                raise NotFound("Slika ulova nije pronađena.")
            return image
