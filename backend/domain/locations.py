from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Dict, FrozenSet, Optional, Tuple


class LocationDifficulty(str, Enum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


LOCATION_TAG_CODES = frozenset(
    {
        "night_fishing",
        "free",
        "child_friendly",
        "permit_required",
    }
)


class LocationValidationError(ValueError):
    def __init__(self, fields: Dict[str, str]) -> None:
        self.fields = dict(fields)
        super().__init__("Invalid location details")


@dataclass(frozen=True)
class LocationDetails:
    name: str
    latitude: Decimal
    longitude: Decimal
    water_type: str
    target_species_ids: Tuple[int, ...]
    recommended_season: str
    recommended_time_of_day: str
    duration_minutes: int
    difficulty: LocationDifficulty
    recommended_fisher_count: int
    equipment_bait: str
    technique_steps: str
    tags: FrozenSet[str]

    def __post_init__(self) -> None:
        errors: Dict[str, str] = {}

        self._validate_text(errors, "name", self.name, 150)
        self._validate_coordinate(errors, "latitude", self.latitude, -90, 90)
        self._validate_coordinate(errors, "longitude", self.longitude, -180, 180)
        self._validate_text(errors, "water_type", self.water_type, 50)
        self._validate_text(errors, "recommended_season", self.recommended_season)
        self._validate_text(
            errors, "recommended_time_of_day", self.recommended_time_of_day
        )
        self._validate_text(errors, "equipment_bait", self.equipment_bait)
        self._validate_text(errors, "technique_steps", self.technique_steps)

        if not isinstance(self.target_species_ids, tuple) or not self.target_species_ids:
            errors["target_species_ids"] = "At least one target species is required."
        elif any(
            isinstance(species_id, bool)
            or not isinstance(species_id, int)
            or species_id <= 0
            for species_id in self.target_species_ids
        ):
            errors["target_species_ids"] = "Target species IDs must be positive integers."
        elif len(set(self.target_species_ids)) != len(self.target_species_ids):
            errors["target_species_ids"] = "Target species IDs must be unique."

        if (
            isinstance(self.duration_minutes, bool)
            or not isinstance(self.duration_minutes, int)
            or self.duration_minutes <= 0
        ):
            errors["duration_minutes"] = "Duration must be a positive whole number."

        if not isinstance(self.difficulty, LocationDifficulty):
            errors["difficulty"] = "Choose a supported difficulty."

        if (
            isinstance(self.recommended_fisher_count, bool)
            or not isinstance(self.recommended_fisher_count, int)
            or self.recommended_fisher_count <= 0
        ):
            errors["recommended_fisher_count"] = (
                "Recommended fisher count must be a positive whole number."
            )

        if not isinstance(self.tags, frozenset):
            errors["tags"] = "Tags must be provided as a set."
        elif not all(isinstance(tag, str) for tag in self.tags):
            errors["tags"] = "Tags must use supported tag codes."
        else:
            unknown_tags = self.tags - LOCATION_TAG_CODES
            if unknown_tags:
                errors["tags"] = "Unsupported tag code."

        if errors:
            raise LocationValidationError(errors)

    @staticmethod
    def _validate_text(
        errors: Dict[str, str],
        field: str,
        value: str,
        max_length: Optional[int] = None,
    ) -> None:
        if not isinstance(value, str) or not value.strip():
            errors[field] = "This field is required."
        elif max_length is not None and len(value.strip()) > max_length:
            errors[field] = "This field is too long."

    @staticmethod
    def _validate_coordinate(
        errors: Dict[str, str],
        field: str,
        value: Decimal,
        minimum: int,
        maximum: int,
    ) -> None:
        if not isinstance(value, Decimal) or not value.is_finite():
            errors[field] = "Coordinate must be a finite decimal number."
        elif value < minimum or value > maximum:
            errors[field] = "Coordinate is outside the allowed range."
