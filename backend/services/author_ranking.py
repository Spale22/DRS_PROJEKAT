import json
from typing import Callable, TypedDict, cast

from backend.services.ranking_cache import Ranking, RankingCache


TOP_AUTHOR_LIMIT = 20
REPORT_AUTHOR_LIMIT = 5


class RankedAuthor(TypedDict):
    id: str
    first_name: str
    last_name: str
    average_rating: float
    rated_location_count: int


class AuthorRanking:
    def __init__(
        self, read: Callable[[int], list[RankedAuthor]], cache: RankingCache
    ) -> None:
        self._read = read
        self._cache = cache

    def top_authors(self) -> list[RankedAuthor]:
        def load() -> bytes:
            return json.dumps(self._read(TOP_AUTHOR_LIMIT), ensure_ascii=False).encode(
                "utf-8"
            )

        return cast(
            list[RankedAuthor],
            json.loads(self._cache.get_or_load(Ranking.AUTHORS, load)),
        )


def report_authors(read: Callable[[int], list[RankedAuthor]]) -> list[RankedAuthor]:
    return read(REPORT_AUTHOR_LIMIT)
