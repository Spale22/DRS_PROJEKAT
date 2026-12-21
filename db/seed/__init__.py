from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert

from backend.bootstrap.config import Settings
from backend.infra.persistence.database import Database, build_engine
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


def seed() -> None:
    settings = Settings.from_env()
    database = Database(build_engine(settings.database_url, settings=settings.database))

    try:
        with database.sessions.begin() as session:
            for name in FISH_SPECIES:
                existing = session.scalar(
                    select(FishSpecies.id).where(FishSpecies.name == name)
                )
                if existing is None:
                    session.execute(insert(FishSpecies).values(name=name))

            for code, name in TAGS:
                existing = session.scalar(select(Tag.id).where(Tag.code == code))
                if existing is None:
                    session.execute(insert(Tag).values(code=code, name=name))
    finally:
        database.engine.dispose()


if __name__ == "__main__":
    seed()