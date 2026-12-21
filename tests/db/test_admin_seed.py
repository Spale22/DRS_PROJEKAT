from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier

import pytest
from sqlalchemy import func, select
from werkzeug.security import check_password_hash

from backend.infra.persistence.models import FishSpecies, Tag, User
from db.seed import TAGS
from db.seed.users import AdminCredentials, seed_admin


def test_admin_seed_is_idempotent_and_preserves_existing_password(user_database):
    with user_database.sessions.begin() as session:
        user = seed_admin(session, AdminCredentials(" Admin@Example.test ", "first-password"))
        user_id, password_hash = user.id, user.password_hash
        assert user.role == "admin"
        assert check_password_hash(password_hash, "first-password")

    with user_database.sessions.begin() as session:
        user = seed_admin(session, AdminCredentials("admin@example.test", "different-password"))
        assert user.id == user_id
        assert user.password_hash == password_hash

    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_admin_seed_never_promotes_existing_fisher(user_database):
    with user_database.sessions.begin() as session:
        session.add(User(
            first_name="Existing", last_name="Fisher", email="admin@example.test",
            password_hash="original-hash", birth_date=date(2000, 1, 1),
            gender="unspecified", country="Srbija", street="Primer", street_number="12A",
        ))

    with pytest.raises(ValueError, match="non-administrator"):
        with user_database.sessions.begin() as session:
            seed_admin(session, AdminCredentials("ADMIN@example.test", "seed-password"))

    with user_database.sessions() as session:
        user = session.scalar(select(User))
        assert user.role == "fisher"
        assert user.password_hash == "original-hash"
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_admin_seed_obeys_callers_rollback(user_database):
    with pytest.raises(RuntimeError, match="abort"):
        with user_database.sessions.begin() as session:
            seed_admin(session, AdminCredentials("admin@example.test", "seed-password"))
            raise RuntimeError("abort")
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_concurrent_admin_seeds_create_one_identity(user_database):
    barrier = Barrier(2)
    credentials = AdminCredentials("admin@example.test", "seed-password")

    def seed_once():
        barrier.wait(timeout=5)
        with user_database.sessions.begin() as session:
            user_id = seed_admin(session, credentials).id
        return user_id

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: seed_once(), range(2)))
    assert results[0] == results[1]
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_seed_command_preserves_dictionary_seed_and_can_be_repeated(user_database):
    env = dict(
        os.environ,
        DATABASE_URL=user_database.engine.url.render_as_string(hide_password=False),
        REDIS_URL="redis://unused:6379/0",
        ADMIN_EMAIL="Admin@example.test",
        ADMIN_PASSWORD="seed-command-password",
    )
    root = Path(__file__).resolve().parents[2]
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, "-m", "db.seed"],
            cwd=root, env=env, capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stderr
        assert env["ADMIN_PASSWORD"] not in result.stdout + result.stderr

    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1
        assert session.scalar(select(User.role)) == "admin"
        species = set(session.scalars(select(FishSpecies.name)))
        tags = dict(session.execute(select(Tag.code, Tag.name)).tuples().all())
        assert len(species) == 7
        assert {"Šaran", "Smuđ"} <= species
        assert "Smudj" not in species
        assert len(tags) == len(TAGS) == 4
        assert tags["night_fishing"] == "Noćni ribolov"
