"""Profile image use cases. B supplies validation and transaction-bound storage."""

from dataclasses import dataclass
import re
from typing import Callable, Optional, Protocol

from backend.services.authentication import CurrentUser
from backend.services.errors import Forbidden, NotFound, Unavailable, ValidationError
from backend.services.profile import ProfileUsers
from backend.services.ranking_cache import RankingChange
from backend.services.unit_of_work import UnitOfWork


MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


@dataclass(frozen=True)
class ProfileImage:
    """B's validated, re-encoded bytes; constructing this DTO does not decode images."""

    content: bytes
    mime_type: str
    width: int
    height: int

    def __post_init__(self):
        if (
            not isinstance(self.content, bytes)
            or not 0 < len(self.content) <= MAX_IMAGE_BYTES
        ):
            raise ValidationError(
                "Slika mora imati najviše 5 MiB.",
                {"image": "Neispravna veličina slike."},
            )
        if self.mime_type not in IMAGE_TYPES or any(
            type(size) is not int or not 0 < size <= 4096
            for size in (self.width, self.height)
        ):
            raise ValidationError(
                "Slika nije ispravna.",
                {"image": "Dozvoljeni su JPEG, PNG i WebP do 4096 × 4096 piksela."},
            )


class ProfileImageUsers(ProfileUsers, Protocol):
    def role_of(self, user_id: str) -> str: ...


class ProfileImages(Protocol):
    """A's consumption boundary, to be implemented by adapting B's shared storage.

    All methods use the surrounding UoW's SQL session, without their own commit.
    read returns None only when the owner has no image; dependency errors propagate.
    """

    def read(self, user_id: str) -> Optional[ProfileImage]: ...

    def store(self, user_id: str, image: ProfileImage) -> None: ...

    def delete(self, user_id: str) -> bool: ...


class ProfileImageUnitOfWork(UnitOfWork, Protocol):
    @property
    def users(self) -> ProfileImageUsers: ...

    @property
    def images(self) -> ProfileImages: ...


class ProfileImageService:
    def __init__(
        self,
        uow_factory: Optional[Callable[[], ProfileImageUnitOfWork]] = None,
        prepare: Optional[Callable[[bytes], ProfileImage]] = None,
        invalidate: Optional[Callable[[RankingChange], bool]] = None,
    ):
        if (uow_factory is None) != (prepare is None):
            raise ValueError(
                "Provide both B's image validation and transaction-bound storage."
            )
        self._uow_factory = uow_factory
        self._prepare = prepare
        self._invalidate = invalidate

    def _factory(self) -> Callable[[], ProfileImageUnitOfWork]:
        if self._uow_factory is None:
            raise Unavailable(
                "Profilna slika trenutno nije dostupna. Pokušajte kasnije."
            )
        return self._uow_factory

    @staticmethod
    def _writer(actor: CurrentUser):
        if actor.role not in ("fisher", "author"):
            raise Forbidden("Nemate dozvolu za izmenu profilne slike.")

    def read(self, actor: CurrentUser, user_id: str) -> ProfileImage:
        if (
            not re.fullmatch(r"[1-9][0-9]{0,19}", user_id)
            or int(user_id) > 18446744073709551615
        ):
            raise NotFound("Slika nije pronađena.")
        factory = self._factory()
        with factory() as uow:
            uow.users.read(actor)
            if user_id != actor.id:
                role = uow.users.role_of(user_id)
                if actor.role != "admin" and role != "author":
                    raise Forbidden("Nemate dozvolu za pristup ovoj slici.")
            image = uow.images.read(user_id)
            if image is None:
                raise NotFound("Slika nije pronađena.")
            return image

    def store(self, actor: CurrentUser, content: bytes) -> None:
        self._writer(actor)
        if not content or len(content) > MAX_IMAGE_BYTES:
            raise ValidationError(
                "Slika mora imati najviše 5 MiB.",
                {"image": "Izaberite sliku do 5 MiB."},
            )
        factory = self._factory()
        # B decodes/re-encodes and strips metadata before the short SQL transaction.
        assert self._prepare is not None
        image = self._prepare(content)
        with factory() as uow:
            uow.users.read(actor, lock=True)
            uow.images.store(actor.id, image)
            uow.commit()
        if actor.role == "author" and self._invalidate is not None:
            self._invalidate(RankingChange.AUTHOR_PROFILE)

    def delete(self, actor: CurrentUser) -> None:
        self._writer(actor)
        factory = self._factory()
        with factory() as uow:
            uow.users.read(actor, lock=True)
            removed = uow.images.delete(actor.id)
            uow.commit()
        if removed and actor.role == "author" and self._invalidate is not None:
            self._invalidate(RankingChange.AUTHOR_PROFILE)
