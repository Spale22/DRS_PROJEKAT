"""Use cases and application DTOs for locations and their interactions."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Callable, Mapping, Optional, Protocol

from backend.domain.locations import (
    LocationDetails,
    LocationDifficulty,
    LocationValidationError,
)
from backend.services.authentication import CurrentUser
from backend.services.errors import Forbidden, NotFound, ValidationError
from backend.services.ranking_cache import Ranking, RankingCache, RankingChange
from backend.services.unit_of_work import UnitOfWork


LOCATION_ROLES = frozenset({"fisher", "author"})
POPULAR_LOCATION_LIMIT = 20
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_PAGE = (2**63 - 1) // MAX_PAGE_SIZE + 1


@dataclass(frozen=True)
class CatalogItem:
    id: str
    name: str
    code: Optional[str] = None


@dataclass(frozen=True)
class LocationSummary:
    id: str
    author_id: Optional[str]
    author_name: Optional[str]
    name: str
    latitude: Decimal
    longitude: Decimal
    water_type: str
    target_species: tuple[CatalogItem, ...]
    recommended_season: str
    recommended_time_of_day: str
    duration_minutes: int
    difficulty: str
    recommended_fisher_count: int
    equipment_bait: str
    technique_steps: str
    tags: tuple[CatalogItem, ...]
    average_rating: Optional[float]
    rating_count: int
    favorite_count: int
    comment_count: int
    my_rating: Optional[int]
    is_favorite: bool
    has_image: bool
    created_at: datetime
    updated_at: datetime
    can_edit: bool
    can_delete: bool
    can_rate: bool
    is_following: bool = False


@dataclass(frozen=True)
class LocationPage:
    items: tuple[LocationSummary, ...]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class CommentPage:
    items: tuple["LocationComment", ...]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class LocationComment:
    id: str
    user_id: Optional[str]
    author_name: str
    title: str
    body: str
    created_at: datetime
    has_image: bool


class ImagePayload(Protocol):
    @property
    def content(self) -> bytes: ...

    @property
    def mime_type(self) -> str: ...

    @property
    def width(self) -> int: ...

    @property
    def height(self) -> int: ...


class LocationRepository(Protocol):
    def catalogs(self) -> tuple[list[CatalogItem], list[CatalogItem]]: ...

    def list_locations(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage: ...

    def popular_location_ids(self) -> list[str]: ...

    def locations_by_ids(
        self, user_id: int, location_ids: tuple[int, ...]
    ) -> list[LocationSummary]: ...

    def favorites(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage: ...

    def followed_locations(
        self,
        user_id: int,
        *,
        page: int,
        page_size: int,
        search: Optional[str],
        water_type: Optional[str],
    ) -> LocationPage: ...

    def get_location(
        self, location_id: int, user_id: int, *, lock: bool = False
    ) -> LocationSummary: ...

    def details_for(self, location: LocationSummary) -> LocationDetails: ...

    def create_location(
        self, author_id: int, details: LocationDetails, image: ImagePayload
    ) -> LocationSummary: ...

    def update_location(
        self,
        location_id: int,
        details: LocationDetails,
        image: Optional[ImagePayload],
    ) -> LocationSummary: ...

    def delete_location(self, location_id: int) -> None: ...

    def set_rating(self, location_id: int, user_id: int, score: int) -> bool: ...

    def set_favorite(self, location_id: int, user_id: int, favorite: bool) -> bool: ...

    def set_follow(self, location_id: int, user_id: int, following: bool) -> bool: ...

    def list_comments(
        self, location_id: int, *, page: int, page_size: int
    ) -> CommentPage: ...

    def create_comment(
        self,
        location_id: int,
        user_id: int,
        title: str,
        body: str,
        image: Optional[ImagePayload],
    ) -> tuple[LocationComment, Optional[int]]: ...

    def read_location_image(self, location_id: int) -> Optional[ImagePayload]: ...

    def read_comment_image(self, comment_id: int) -> Optional[ImagePayload]: ...


class LocationUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self): ...

    @property
    def locations(self) -> LocationRepository: ...


def _location_details(
    values: Mapping[str, object],
) -> LocationDetails:
    try:
        return LocationDetails(
            name=values["name"],
            latitude=values["latitude"],
            longitude=values["longitude"],
            water_type=values["water_type"],
            target_species_ids=tuple(values["target_species_ids"]),
            recommended_season=values["recommended_season"],
            recommended_time_of_day=values["recommended_time_of_day"],
            duration_minutes=values["duration_minutes"],
            difficulty=LocationDifficulty(values["difficulty"]),
            recommended_fisher_count=values["recommended_fisher_count"],
            equipment_bait=values["equipment_bait"],
            technique_steps=values["technique_steps"],
            tags=frozenset(values["tag_codes"]),
        )
    except LocationValidationError as error:
        raise ValidationError("Podaci lokacije nisu ispravni.", error.fields) from None
    except (KeyError, TypeError, ValueError):
        raise ValidationError(
            "Podaci lokacije nisu ispravni.",
            {"_schema": "Pošaljite ispravne podatke lokacije."},
        ) from None


def _actor_id(actor: CurrentUser) -> int:
    try:
        value = int(actor.id)
    except (TypeError, ValueError):
        raise NotFound("Lokacija nije pronađena.") from None
    if not 0 < value <= 18446744073709551615 or str(value) != actor.id:
        raise NotFound("Lokacija nije pronađena.")
    return value


def _location_id(value: str | int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise NotFound("Lokacija nije pronađena.") from None
    if parsed <= 0 or parsed > 18446744073709551615 or str(parsed) != str(value):
        raise NotFound("Lokacija nije pronađena.")
    return parsed


class LocationService:
    def __init__(
        self,
        uow_factory: Callable[[], LocationUnitOfWork],
        *,
        process_image: Callable[[bytes], ImagePayload],
        invalidate: Callable[[RankingChange], bool],
        enqueue_comment_email: Callable[[int], Optional[str]],
        ranking_cache: RankingCache,
    ) -> None:
        self._uow_factory = uow_factory
        self._process_image = process_image
        self._invalidate = invalidate
        self._enqueue_comment_email = enqueue_comment_email
        self._ranking_cache = ranking_cache

    @staticmethod
    def _active_user(
        uow: LocationUnitOfWork, actor: CurrentUser, *, lock: bool = False
    ):
        account = uow.users.account(actor, lock=lock)
        if account.role != actor.role:
            raise Forbidden("Uloga naloga više nije važeća.")
        return account

    @staticmethod
    def _require_interaction_role(actor: CurrentUser) -> None:
        if actor.role not in LOCATION_ROLES:
            raise Forbidden("Samo ribolovac ili autor može koristiti ovu funkciju.")

    @staticmethod
    def _can_edit(actor: CurrentUser, location: LocationSummary) -> bool:
        return actor.role == "author" and location.author_id == actor.id

    @staticmethod
    def _can_delete(actor: CurrentUser, location: LocationSummary) -> bool:
        return LocationService._can_edit(actor, location) or (
            actor.role == "admin" and location.author_id is None
        )

    def catalogs(
        self, actor: CurrentUser
    ) -> tuple[list[CatalogItem], list[CatalogItem]]:
        with self._uow_factory() as uow:
            self._active_user(uow, actor)
            return uow.locations.catalogs()

    def list_locations(
        self,
        actor: CurrentUser,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        search: Optional[str] = None,
        water_type: Optional[str] = None,
    ) -> LocationPage:
        self.validate_page(page, page_size)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            result = uow.locations.list_locations(
                user.id,
                page=page,
                page_size=page_size,
                search=search.strip() if search else None,
                water_type=water_type,
            )
        return self._present_page(actor, result)

    def popular_locations(self, actor: CurrentUser) -> list[LocationSummary]:
        import json

        actor_id = _actor_id(actor)
        with self._uow_factory() as uow:
            self._active_user(uow, actor)

        def load_ids() -> bytes:
            with self._uow_factory() as uow:
                return json.dumps(
                    uow.locations.popular_location_ids(),
                    separators=(",", ":"),
                ).encode("ascii")

        cached_ids = json.loads(
            self._ranking_cache.get_or_load(Ranking.LOCATIONS, load_ids)
        )
        if not isinstance(cached_ids, list) or any(
            not isinstance(value, str)
            or not value.isdecimal()
            or not 0 < int(value) <= 18446744073709551615
            or str(int(value)) != value
            for value in cached_ids
        ):
            raise RuntimeError("Cached popular-location IDs are malformed.")
        with self._uow_factory() as uow:
            rows = uow.locations.locations_by_ids(
                actor_id, tuple(int(value) for value in cached_ids)
            )
        return [self._present(actor, row) for row in rows]

    def favorites(
        self,
        actor: CurrentUser,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        search: Optional[str] = None,
        water_type: Optional[str] = None,
    ) -> LocationPage:
        self.validate_page(page, page_size)
        self._require_interaction_role(actor)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            result = uow.locations.favorites(
                user.id,
                page=page,
                page_size=page_size,
                search=search.strip() if search else None,
                water_type=water_type,
            )
        return self._present_page(actor, result)

    def followed_locations(
        self,
        actor: CurrentUser,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        search: Optional[str] = None,
        water_type: Optional[str] = None,
    ) -> LocationPage:
        self.validate_page(page, page_size)
        self._require_interaction_role(actor)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            result = uow.locations.followed_locations(
                user.id,
                page=page,
                page_size=page_size,
                search=search.strip() if search else None,
                water_type=water_type,
            )
        return self._present_page(actor, result)

    def get_location(
        self, actor: CurrentUser, location_id: str | int
    ) -> LocationSummary:
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            location = uow.locations.get_location(parsed_id, user.id)
        return self._present(actor, location)

    def create_location(
        self,
        actor: CurrentUser,
        values: Mapping[str, object],
        image_content: bytes,
    ) -> LocationSummary:
        if actor.role != "author":
            raise Forbidden("Samo autor može objaviti lokaciju.")
        details = _location_details(values)
        image = self._process_image(image_content)
        actor_id = _actor_id(actor)
        with self._uow_factory() as uow:
            self._active_user(uow, actor, lock=True)
            location = uow.locations.create_location(actor_id, details, image)
            uow.commit()
        self._invalidate(RankingChange.LOCATION)
        return self._present(actor, location)

    def update_location(
        self,
        actor: CurrentUser,
        location_id: str | int,
        changes: Mapping[str, object],
        image_content: Optional[bytes] = None,
    ) -> LocationSummary:
        parsed_id = _location_id(location_id)
        if image_content is not None:
            with self._uow_factory() as uow:
                user = self._active_user(uow, actor)
                location = uow.locations.get_location(parsed_id, user.id)
                if not self._can_edit(actor, location):
                    raise Forbidden("Možete menjati samo lokaciju koju ste objavili.")
        image = (
            self._process_image(image_content) if image_content is not None else None
        )
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            before = uow.locations.get_location(parsed_id, user.id, lock=True)
            if not self._can_edit(actor, before):
                raise Forbidden("Možete menjati samo lokaciju koju ste objavili.")
            merged = self._merge_changes(uow.locations.details_for(before), changes)
            updated = uow.locations.update_location(parsed_id, merged, image)
            changed = (
                self._details_changed(uow.locations.details_for(before), merged)
                or image is not None
            )
            uow.commit()
        if changed:
            self._invalidate(RankingChange.LOCATION)
        return self._present(actor, updated)

    def delete_location(self, actor: CurrentUser, location_id: str | int) -> None:
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            location = uow.locations.get_location(parsed_id, user.id, lock=True)
            if not self._can_delete(actor, location):
                raise Forbidden(
                    "Lokaciju može obrisati njen autor; administrator može obrisati samo lokaciju bez autora."
                )
            uow.locations.delete_location(parsed_id)
            uow.commit()
        self._invalidate(RankingChange.LOCATION)

    def rate_location(
        self, actor: CurrentUser, location_id: str | int, score: int
    ) -> LocationSummary:
        self._require_interaction_role(actor)
        if type(score) is not int or not 1 <= score <= 5:
            raise ValidationError(
                "Ocena nije ispravna.", {"score": "Ocena mora biti ceo broj od 1 do 5."}
            )
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            location = uow.locations.get_location(parsed_id, user.id, lock=True)
            if location.author_id == actor.id:
                raise Forbidden("Ne možete oceniti lokaciju koju ste objavili.")
            changed = uow.locations.set_rating(parsed_id, user.id, score)
            result = uow.locations.get_location(parsed_id, user.id)
            uow.commit()
        if changed:
            self._invalidate(RankingChange.RATING)
        return self._present(actor, result)

    def set_favorite(
        self, actor: CurrentUser, location_id: str | int, favorite: bool
    ) -> LocationSummary:
        self._require_interaction_role(actor)
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            uow.locations.get_location(parsed_id, user.id, lock=True)
            changed = uow.locations.set_favorite(parsed_id, user.id, favorite)
            result = uow.locations.get_location(parsed_id, user.id)
            uow.commit()
        if changed:
            self._invalidate(RankingChange.FAVORITE)
        return self._present(actor, result)

    def set_follow(
        self, actor: CurrentUser, location_id: str | int, following: bool
    ) -> LocationSummary:
        self._require_interaction_role(actor)
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            uow.locations.get_location(parsed_id, user.id, lock=True)
            uow.locations.set_follow(parsed_id, user.id, following)
            result = uow.locations.get_location(parsed_id, user.id)
            uow.commit()
        return self._present(actor, result)

    def list_comments(
        self,
        actor: CurrentUser,
        location_id: str | int,
        *,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> CommentPage:
        self.validate_page(page, page_size)
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            uow.locations.get_location(parsed_id, user.id)
            return uow.locations.list_comments(
                parsed_id, page=page, page_size=page_size
            )

    def create_comment(
        self,
        actor: CurrentUser,
        location_id: str | int,
        title: str,
        body: str,
        image_content: Optional[bytes] = None,
    ) -> tuple[LocationComment, Optional[str], bool]:
        self._require_interaction_role(actor)
        self._validate_comment(title, body)
        parsed_id = _location_id(location_id)
        image = (
            self._process_image(image_content) if image_content is not None else None
        )
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor, lock=True)
            uow.locations.get_location(parsed_id, user.id, lock=True)
            comment, author_id = uow.locations.create_comment(
                parsed_id, user.id, title.strip(), body.strip(), image
            )
            uow.commit()
        job_id = (
            self._enqueue_comment_email(int(comment.id))
            if author_id is not None
            else None
        )
        return comment, job_id, author_id is not None

    def read_location_image(self, actor: CurrentUser, location_id: str | int):
        parsed_id = _location_id(location_id)
        with self._uow_factory() as uow:
            user = self._active_user(uow, actor)
            uow.locations.get_location(parsed_id, user.id)
            image = uow.locations.read_location_image(parsed_id)
            if image is None:
                raise NotFound("Slika lokacije nije pronađena.")
            return image

    def read_comment_image(self, actor: CurrentUser, comment_id: str | int):
        parsed_id = _location_id(comment_id)
        with self._uow_factory() as uow:
            self._active_user(uow, actor)
            image = uow.locations.read_comment_image(parsed_id)
            if image is None:
                raise NotFound("Slika komentara nije pronađena.")
            return image

    @classmethod
    def _present(cls, actor: CurrentUser, location: LocationSummary) -> LocationSummary:
        return replace(
            location,
            can_edit=cls._can_edit(actor, location),
            can_delete=cls._can_delete(actor, location),
            can_rate=actor.role in LOCATION_ROLES and location.author_id != actor.id,
        )

    @classmethod
    def _present_page(cls, actor: CurrentUser, page: LocationPage) -> LocationPage:
        return replace(
            page, items=tuple(cls._present(actor, item) for item in page.items)
        )

    @staticmethod
    def validate_page(page: int, page_size: int) -> None:
        if type(page) is not int or not 1 <= page <= MAX_PAGE:
            raise ValidationError(
                "Paginacija nije ispravna.",
                {"page": f"Stranica mora biti ceo broj od 1 do {MAX_PAGE}."},
            )
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValidationError(
                "Paginacija nije ispravna.",
                {"page_size": f"Veličina stranice mora biti od 1 do {MAX_PAGE_SIZE}."},
            )

    @staticmethod
    def _validate_comment(title: str, body: str) -> None:
        errors = {}
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 150:
            errors["title"] = "Naslov je obavezan i može imati najviše 150 znakova."
        if not isinstance(body, str) or not body.strip() or len(body.strip()) > 5000:
            errors["body"] = "Tekst je obavezan i može imati najviše 5000 znakova."
        if errors:
            raise ValidationError("Komentar nije ispravan.", errors)

    @staticmethod
    def _merge_changes(
        current: LocationDetails, changes: Mapping[str, object]
    ) -> LocationDetails:
        values = {
            "name": current.name,
            "latitude": current.latitude,
            "longitude": current.longitude,
            "water_type": current.water_type,
            "target_species_ids": current.target_species_ids,
            "recommended_season": current.recommended_season,
            "recommended_time_of_day": current.recommended_time_of_day,
            "duration_minutes": current.duration_minutes,
            "difficulty": current.difficulty.value,
            "recommended_fisher_count": current.recommended_fisher_count,
            "equipment_bait": current.equipment_bait,
            "technique_steps": current.technique_steps,
            "tag_codes": current.tags,
        }
        unknown = set(changes) - set(values)
        if unknown:
            raise ValidationError(
                "Podaci lokacije nisu ispravni.",
                {key: "Ovo polje nije dozvoljeno." for key in unknown},
            )
        values.update(changes)
        return _location_details(values)

    @staticmethod
    def _details_changed(before: LocationDetails, after: LocationDetails) -> bool:
        return before != after
