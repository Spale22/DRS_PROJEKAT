"""Seed the administrator, catalogs and optional demo fixtures."""

import os

from backend.bootstrap.config import DatabaseSettings, database_url
from backend.bootstrap.demo_config import DEMO_ENVIRONMENTS
from backend.infra.persistence.database import Database, build_engine
from db.seed import seed_catalogs
from db.seed.demo import seed_demo
from db.seed.users import AdminCredentials, seed_admin


def main() -> None:
    # database_url loads the existing local .env convention before reading credentials.
    url = database_url()
    credentials = AdminCredentials.from_env(os.environ)
    demo_enabled = os.environ.get("DEMO_SEED_ENABLED", "false").strip().lower()
    if demo_enabled not in {"true", "false"}:
        raise ValueError("DEMO_SEED_ENABLED must be true or false.")
    if demo_enabled == "true" and os.environ.get("APP_ENV") not in DEMO_ENVIRONMENTS:
        raise ValueError("Demo seeding requires APP_ENV=development, test or demo.")
    engine = build_engine(url, settings=DatabaseSettings.from_env())
    try:
        with Database(engine).sessions.begin() as session:
            admin = seed_admin(session, credentials)
            seed_catalogs(session)
            if demo_enabled == "true":
                seed_demo(session, admin)
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error)) from None
