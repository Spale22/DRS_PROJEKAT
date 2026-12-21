"""Editable demo scenarios. Keys refer to other fixtures, never to SQL IDs."""

from datetime import date
from decimal import Decimal


PROFILE_WATER_COLOR = "#418d81"
PEOPLE = {
    "author1": ("Ana", "Jovanović", "author"),
    "author2": ("Milan", "Petrović", "author"),
    "author3": ("Jelena", "Nikolić", "author"),
    "fisher1": ("Nikola", "Stojanović", "fisher"),
    "fisher2": ("Ivana", "Marković", "fisher"),
}

LOCATIONS = {
    "danube": {
        "author": "author1", "name": "Demo: Dunav kod Zemuna",
        "latitude": Decimal("44.847900"), "longitude": Decimal("20.414900"),
        "water_type": "Reka", "recommended_season": "Proleće", "recommended_time_of_day": "Jutro",
        "duration_minutes": 120, "difficulty": "intermediate", "recommended_fisher_count": 2,
        "equipment_bait": "Feeder štap, hranilica i kukuruz.",
        "technique_steps": "Pronađite mirniji deo toka i hranite isto mesto.",
        "species": ("Šaran", "Deverika"), "tags": ("permit_required", "night_fishing"),
        "water_color": "#246e97",
    },
    "ada": {
        "author": "author1", "name": "Demo: Savsko jezero kod Ade",
        "latitude": Decimal("44.786600"), "longitude": Decimal("20.413700"),
        "water_type": "Jezero", "recommended_season": "Leto", "recommended_time_of_day": "Veče",
        "duration_minutes": 90, "difficulty": "beginner", "recommended_fisher_count": 3,
        "equipment_bait": "Plovak i mala udica sa crvićima.",
        "technique_steps": "Zabacite uz rub vegetacije i pratite plovak.",
        "species": ("Deverika", "Amur"), "tags": ("child_friendly",),
        "water_color": "#418d81",
    },
    "silver": {
        "author": "author2", "name": "Demo: Srebrno jezero",
        "latitude": Decimal("44.765400"), "longitude": Decimal("21.470600"),
        "water_type": "Jezero", "recommended_season": "Jesen", "recommended_time_of_day": "Jutro",
        "duration_minutes": 150, "difficulty": "beginner", "recommended_fisher_count": 2,
        "equipment_bait": "Feeder štap i malo zrna kukuruza.",
        "technique_steps": "Počnite pliće pa pomerajte mamac ka dubljoj vodi.",
        "species": ("Šaran", "Amur"), "tags": ("permit_required", "child_friendly"),
        "water_color": "#506da1",
    },
    "drina": {
        "author": "author3", "name": "Demo: Drina kod Bajine Bašte",
        "latitude": Decimal("43.990900"), "longitude": Decimal("19.548900"),
        "water_type": "Reka", "recommended_season": "Jesen", "recommended_time_of_day": "Popodne",
        "duration_minutes": 180, "difficulty": "advanced", "recommended_fisher_count": 2,
        "equipment_bait": "Varaličarski štap i dubokoroneća varalica.",
        "technique_steps": "Vodite varalicu duž prelaza između brzog i sporog toka.",
        "species": ("Mladica", "Smuđ"), "tags": ("permit_required",),
        "water_color": "#3c826f",
    },
}

# Each entry identifies the app user, location and fixture values.
RATINGS = (
    ("fisher1", "danube", 5), ("fisher2", "danube", 4),
    ("fisher2", "ada", 4), ("fisher1", "silver", 5), ("fisher2", "silver", 5),
    ("fisher1", "drina", 3), ("author2", "drina", 4),
)
FAVORITES = (("fisher1", "danube"), ("fisher1", "silver"), ("fisher2", "ada"))
FOLLOWS = (("fisher1", "danube"), ("fisher2", "danube"), ("fisher2", "silver"))
COMMENTS = (
    ("fisher1", "danube", "Jutarnji izlazak", "Najviše aktivnosti sam video uz mirniji deo obale."),
    ("fisher2", "silver", "Prilaz jezeru", "Na ovom delu ima dovoljno mesta za dva štapa."),
    ("fisher2", "drina", "Posle kiše", "Tok je bio brži nego prethodnog dana."),
)
CATCHES = (
    ("fisher1", "danube", "Šaran", "4.850", "61.00", date(2026, 10, 3), True),
    ("fisher2", "danube", "Deverika", "1.200", "38.50", date(2026, 10, 5), False),
    ("fisher2", "ada", "Deverika", "0.950", "33.00", date(2026, 10, 9), False),
    ("fisher1", "silver", "Šaran", "6.200", "72.00", date(2026, 10, 11), True),
    ("fisher2", "silver", "Šaran", "3.650", "54.00", date(2026, 10, 12), True),
    ("author2", "drina", "Smuđ", "2.750", "55.50", date(2026, 10, 17), False),
)
ROLE_REQUESTS = {
    "author1": "approved", "author2": "approved", "author3": "approved",
    "fisher1": "pending", "fisher2": "rejected",
}
