from db.seed import FISH_SPECIES, TAGS


def test_location_seed_contains_expected_catalog_values():
    assert "Šaran" in FISH_SPECIES
    assert "Smuđ" in FISH_SPECIES
    assert "Smudj" not in FISH_SPECIES
    assert ("night_fishing", "Noćni ribolov") in TAGS
    assert len({code for code, _name in TAGS}) == len(TAGS)
