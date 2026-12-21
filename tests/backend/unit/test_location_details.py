import unittest
from decimal import Decimal

from backend.domain.locations import (
    LOCATION_TAG_CODES,
    LocationDetails,
    LocationDifficulty,
    LocationValidationError,
)


def valid_details(**overrides):
    values = {
        "name": "Dunav kod Banatske Palanke",
        "latitude": Decimal("44.82"),
        "longitude": Decimal("20.45"),
        "water_type": "river",
        "target_species_ids": (1,),
        "recommended_season": "spring",
        "recommended_time_of_day": "morning",
        "duration_minutes": 180,
        "difficulty": LocationDifficulty.INTERMEDIATE,
        "recommended_fisher_count": 2,
        "equipment_bait": "Rod and corn",
        "technique_steps": "Cast near the bank",
        "tags": frozenset({"free"}),
    }
    values.update(overrides)
    return LocationDetails(**values)


class LocationDetailsTests(unittest.TestCase):
    def test_accepts_valid_details_and_coordinate_boundaries(self):
        details = valid_details(
            latitude=Decimal("-90"),
            longitude=Decimal("180"),
            tags=LOCATION_TAG_CODES,
        )

        self.assertEqual(details.latitude, Decimal("-90"))
        self.assertEqual(details.longitude, Decimal("180"))

    def test_rejects_coordinates_outside_geographic_ranges(self):
        with self.assertRaises(LocationValidationError) as caught:
            valid_details(latitude=Decimal("90.0001"), longitude=Decimal("-180.1"))

        self.assertIn("latitude", caught.exception.fields)
        self.assertIn("longitude", caught.exception.fields)

    def test_rejects_non_finite_coordinates(self):
        with self.assertRaises(LocationValidationError) as caught:
            valid_details(latitude=Decimal("NaN"))

        self.assertIn("latitude", caught.exception.fields)

    def test_rejects_missing_or_invalid_target_species_ids(self):
        with self.assertRaises(LocationValidationError) as missing:
            valid_details(target_species_ids=())
        with self.assertRaises(LocationValidationError) as duplicate:
            valid_details(target_species_ids=(1, 1))
        with self.assertRaises(LocationValidationError) as invalid:
            valid_details(target_species_ids=(0,))

        self.assertIn("target_species_ids", missing.exception.fields)
        self.assertIn("target_species_ids", duplicate.exception.fields)
        self.assertIn("target_species_ids", invalid.exception.fields)

    def test_rejects_invalid_duration_fisher_count_difficulty_and_tags(self):
        with self.assertRaises(LocationValidationError) as caught:
            valid_details(
                duration_minutes=0,
                recommended_fisher_count=-1,
                difficulty="expert",
                tags=frozenset({"night_fishing", "unknown"}),
            )

        self.assertEqual(
            set(caught.exception.fields),
            {
                "duration_minutes",
                "recommended_fisher_count",
                "difficulty",
                "tags",
            },
        )

    def test_rejects_required_text_that_is_blank_or_too_long(self):
        with self.assertRaises(LocationValidationError) as caught:
            valid_details(name=" " * 151, water_type=" " * 51)

        self.assertIn("name", caught.exception.fields)
        self.assertIn("water_type", caught.exception.fields)

    def test_season_time_and_positive_integer_storage_boundaries(self):
        valid_details(
            recommended_season="s" * 100,
            recommended_time_of_day="t" * 100,
            duration_minutes=2**31 - 1,
            recommended_fisher_count=2**31 - 1,
        )

        with self.assertRaises(LocationValidationError) as caught:
            valid_details(
                recommended_season="s" * 101,
                recommended_time_of_day="t" * 101,
                duration_minutes=2**31,
                recommended_fisher_count=2**31,
            )
        self.assertEqual(
            set(caught.exception.fields),
            {
                "recommended_season",
                "recommended_time_of_day",
                "duration_minutes",
                "recommended_fisher_count",
            },
        )


if __name__ == "__main__":
    unittest.main()
