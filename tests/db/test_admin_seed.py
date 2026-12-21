from concurrent.futures import ThreadPoolExecutor
from datetime import date
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash

from backend.infra.persistence.models import (
    Catch, CatchImage, Comment, CommentImage, Favorite, FishSpecies, Follow,
    Location, LocationImage, Rating, Tag, User, UserImage,
)
from db.seed import TAGS
from db.seed import demo_data
from db.seed.demo import ROLE_REQUEST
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
        DEMO_SEED_ENABLED="false",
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


def test_demo_seed_reuses_records_and_protects_catalog_links(user_database):
    env = dict(
        os.environ,
        DATABASE_URL=user_database.engine.url.render_as_string(hide_password=False),
        ADMIN_EMAIL="admin@example.test",
        ADMIN_PASSWORD="test-admin-password",
        APP_ENV="test",
        DEMO_SEED_ENABLED="true",
        DEMO_EMAIL_INBOX="shared-inbox@example.test",
    )
    for key in demo_data.PEOPLE:
        env[f"DEMO_{key.upper()}_EMAIL"] = f"{key}@example.test"
        env[f"DEMO_{key.upper()}_PASSWORD"] = f"test-password-{key}"

    for author_password in ("test-password-author1", "rotated-password-author1", "rotated-password-author1"):
        env["DEMO_AUTHOR1_PASSWORD"] = author_password
        result = subprocess.run(
            [sys.executable, "-m", "db.seed"],
            cwd=Path(__file__).resolve().parents[2], env=env,
            capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, result.stderr

    with user_database.sessions() as session:
        accounts = dict(session.execute(select(User.email, User.role)).tuples().all())
        assert accounts == {
            "admin@example.test": "admin",
            **{f"{key}@example.test": person[2] for key, person in demo_data.PEOPLE.items()},
        }
        for user in session.scalars(select(User).where(User.role != "admin")):
            key = user.email.split("@")[0]
            assert check_password_hash(user.password_hash, env[f"DEMO_{key.upper()}_PASSWORD"])
            assert user.auth_version == (2 if key == "author1" else 1)
        for model, expected in (
            (Location, len(demo_data.LOCATIONS)), (LocationImage, len(demo_data.LOCATIONS)),
            (UserImage, len(demo_data.PEOPLE)), (Rating, len(demo_data.RATINGS)),
            (Favorite, len(demo_data.FAVORITES)), (Follow, len(demo_data.FOLLOWS)),
            (Comment, len(demo_data.COMMENTS)), (CommentImage, len(demo_data.COMMENTS)),
            (Catch, len(demo_data.CATCHES)), (CatchImage, sum(catch[-1] for catch in demo_data.CATCHES)),
            (ROLE_REQUEST, len(demo_data.ROLE_REQUESTS)),
        ):
            assert session.scalar(select(func.count()).select_from(model)) == expected

    # Mladica is a location target only, so the catch FK cannot mask a cascading catalog delete.
    for statement in (
        delete(FishSpecies).where(FishSpecies.name == "Mladica"),
        delete(Tag).where(Tag.code == "night_fishing"),
    ):
        with pytest.raises(IntegrityError) as error:
            with user_database.sessions.begin() as session:
                session.execute(statement)
        assert error.value.orig.errno == 1451
