"""Read contracts for catch records and statistics."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Protocol

from backend.services.resource_ids import ResourceId


@dataclass(frozen=True)
class CatchRecord:
    id: str
    location_id: str
    location_name: str
    species_id: str
    species_name: str
    user_id: Optional[str]
    fisher_first_name: Optional[str]
    fisher_last_name: Optional[str]
    weight_kg: Decimal
    length_cm: Decimal
    caught_on: date
    has_image: bool


@dataclass(frozen=True)
class SpeciesCatchCount:
    species_id: str
    species_name: str
    catch_count: int


@dataclass(frozen=True)
class LocationCatchCount:
    location_id: str
    location_name: str
    catch_count: int


class CatchQueries(Protocol):
    """Read-only queries; callers handle authorization and resource existence."""

    def get_record(self, location_id: ResourceId) -> Optional[CatchRecord]:
        """Heaviest catch at a location, then lowest catch ID; None if absent."""
        ...

    def get_author_location_record(
        self, author_id: ResourceId
    ) -> Optional[CatchRecord]:
        """Heaviest catch at any of the author's locations, regardless of fisher."""
        ...

    def count(self) -> int:
        """Count all persisted catches, including anonymous catches."""
        ...

    def counts_by_species(self) -> list[SpeciesCatchCount]:
        """Caught species ordered by catch count DESC, species name ASC, ID ASC."""
        ...

    def most_caught_species(self) -> Optional[SpeciesCatchCount]:
        """First species in the same ordering, or None when there are no catches."""
        ...

    def counts_by_author_locations(
        self, author_id: ResourceId
    ) -> list[LocationCatchCount]:
        """Catch totals for the author's locations, including empty locations."""
        ...
