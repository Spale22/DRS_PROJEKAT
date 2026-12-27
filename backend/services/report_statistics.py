from dataclasses import dataclass

from backend.services.catch_queries import CatchQueries, SpeciesCatchCount


@dataclass(frozen=True)
class CatchStatistics:
    total_catches: int
    most_common_species: SpeciesCatchCount | None


def read_catch_statistics(catches: CatchQueries) -> CatchStatistics:
    # Both values describe the same read, even if catches change concurrently.
    species = catches.counts_by_species()
    return CatchStatistics(
        total_catches=sum(item.catch_count for item in species),
        most_common_species=species[0] if species else None,
    )


@dataclass(frozen=True)
class SiteStatistics:
    authors: int
    fishers: int
    locations: int
    total_catches: int
    most_common_species: SpeciesCatchCount | None
