from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session

from backend.infra.persistence.models import FishSpecies, Tag


FISH_SPECIES = (
    "Šaran",
    "Smuđ",
    "Som",
    "Amur",
    "Tolstolobik",
    "Deverika",
    "Mladica",
)

TAGS = (
    ("night_fishing", "Noćni ribolov"),
    ("free", "Besplatno"),
    ("child_friendly", "Pogodno za decu"),
    ("permit_required", "Potrebna dozvola"),
)


def seed_catalogs(session: Session) -> None:
    for name in FISH_SPECIES:
        if (
            session.scalar(select(FishSpecies.id).where(FishSpecies.name == name))
            is None
        ):
            session.execute(insert(FishSpecies).values(name=name))

    for code, name in TAGS:
        if session.scalar(select(Tag.id).where(Tag.code == code)) is None:
            session.execute(insert(Tag).values(code=code, name=name))
