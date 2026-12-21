"""Run the initial administrator and the existing dictionary seed explicitly."""

import os

from backend.bootstrap.config import DatabaseSettings, database_url
from backend.infra.persistence.database import Database, build_engine
from db.seed import seed as seed_catalogs
from db.seed.users import AdminCredentials, seed_admin


def main() -> None:
    # database_url loads the existing local .env convention before reading credentials.
    url = database_url()
    credentials = AdminCredentials.from_env(os.environ)
    engine = build_engine(url, settings=DatabaseSettings.from_env())
    try:
        with Database(engine).sessions.begin() as session:
            seed_admin(session, credentials)
    finally:
        engine.dispose()
    seed_catalogs()


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error)) from None
