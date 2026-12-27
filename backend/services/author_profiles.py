"""Public author reads, independent of leaderboard membership."""

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from backend.services.catch_queries import CatchRecord
from backend.services.errors import NotFound
from backend.services.locations import DEFAULT_PAGE_SIZE, LocationService
from backend.services.resource_ids import parse_resource_id


@dataclass(frozen=True)
class PublishedLocation:
    id: str
    name: str
    water_type: str
    has_image: bool


@dataclass(frozen=True)
class AuthorDetails:
    id: str
    first_name: str
    last_name: str
    created_at: datetime
    has_image: bool
    average_rating: Optional[float]
    total: int
    locations: tuple[PublishedLocation, ...]


@dataclass(frozen=True)
class AuthorProfile:
    author: AuthorDetails
    page: int
    page_size: int
    largest_catch: Optional[CatchRecord]


class AuthorProfiles:
    def __init__(
        self,
        read: Callable[[int, int, int], Optional[AuthorDetails]],
        record: Callable[[int], Optional[CatchRecord]],
    ) -> None:
        self._read = read
        self._record = record

    def get(
        self, author_id: str, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> AuthorProfile:
        numeric_id = parse_resource_id(author_id, "author_id")
        LocationService.validate_page(page, page_size)
        author = self._read(numeric_id, page, page_size)
        if author is None:
            raise NotFound("Profil autora nije pronađen.")
        return AuthorProfile(
            author, page, page_size, self._record(numeric_id) if author.total else None
        )
