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

from backend.infra.persistence.author_ranking import SqlAlchemyAuthorRankings
from backend.infra.persistence.locations import SqlAlchemyLocations
from backend.infra.persistence.models import (
    Catch,
    CatchImage,
    Comment,
    CommentImage,
    Favorite,
    FishSpecies,
    Follow,
    Location,
    LocationImage,
    Rating,
    RoleRequest,
    Tag,
    User,
    UserImage,
)
from db.seed import TAGS
from db.seed.users import AdminCredentials, seed_admin

pytestmark = pytest.mark.mysql_only


def test_admin_seed_is_idempotent_and_preserves_existing_password(user_database):
    with user_database.sessions.begin() as session:
        user = seed_admin(
            session, AdminCredentials(" Admin@Example.test ", "first-password")
        )
        user_id, password_hash = user.id, user.password_hash
        assert user.role == "admin"
        assert check_password_hash(password_hash, "first-password")

    with user_database.sessions.begin() as session:
        user = seed_admin(
            session, AdminCredentials("admin@example.test", "different-password")
        )
        assert user.id == user_id
        assert user.password_hash == password_hash

    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


def test_admin_seed_never_promotes_existing_fisher(user_database):
    with user_database.sessions.begin() as session:
        session.add(
            User(
                first_name="Existing",
                last_name="Fisher",
                email="admin@example.test",
                password_hash="original-hash",
                birth_date=date(2000, 1, 1),
                gender="unspecified",
                country="Srbija",
                street="Primer",
                street_number="12A",
            )
        )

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
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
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


def test_demo_engine_initialization_is_opt_in_and_idempotent(
    user_database, monkeypatch
):
    from backend.bootstrap.engine import initialize_demo

    for key, value in {
        "DATABASE_URL": user_database.engine.url.render_as_string(hide_password=False),
        "APP_ENV": "test",
        "DEMO_SEED_ENABLED": "false",
        "ADMIN_EMAIL": "admin@example.test",
        "ADMIN_PASSWORD": "test-admin-password",
        "AUTHOR_DEMO_PSWD": "test-author-password",
        "FISHER_DEMO_PSWD": "test-fisher-password",
        "DEMO_EMAIL_INBOX": "",
    }.items():
        monkeypatch.setenv(key, value)

    monkeypatch.setenv("DEMO_SEED", "true")
    initialize_demo()
    with user_database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0

    monkeypatch.setenv("DEMO_SEED_ENABLED", "true")
    initialize_demo()
    with user_database.sessions() as session:
        first_counts = (
            session.scalar(select(func.count()).select_from(User)),
            session.scalar(select(func.count()).select_from(Location)),
            session.scalar(select(func.count()).select_from(FishSpecies)),
            session.scalar(select(func.count()).select_from(Tag)),
        )
        assert first_counts[0] > 0
    initialize_demo()
    with user_database.sessions() as session:
        second_counts = (
            session.scalar(select(func.count()).select_from(User)),
            session.scalar(select(func.count()).select_from(Location)),
            session.scalar(select(func.count()).select_from(FishSpecies)),
            session.scalar(select(func.count()).select_from(Tag)),
        )
        assert second_counts == first_counts
        assert session.scalar(select(func.count()).select_from(Tag)) == len(TAGS)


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
    env["FISHER_DEMO_PSWD"] = "test-password-fishers"
    for author_password in (
        "test-password-authors",
        "rotated-password-authors",
        "rotated-password-authors",
    ):
        env["AUTHOR_DEMO_PSWD"] = author_password
        result = subprocess.run(
            [sys.executable, "-m", "db.seed"],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr

    with user_database.sessions() as session:
        accounts = dict(session.execute(select(User.email, User.role)).tuples().all())
        assert accounts == {
            "admin@example.test": "admin",
            **{f"author{i}@demo.example.test": "author" for i in range(1, 6)},
            **{f"fisher{i}@demo.example.test": "fisher" for i in range(1, 11)},
        }
        for user in session.scalars(select(User).where(User.role != "admin")):
            assert check_password_hash(
                user.password_hash, env[f"{user.role.upper()}_DEMO_PSWD"]
            )
            assert user.auth_version == (2 if user.role == "author" else 1)
        for model, expected in (
            (Location, 20),
            (LocationImage, 20),
            (UserImage, 15),
            (Rating, 133),
            (Favorite, 96),
            (Follow, 70),
            (Comment, 80),
            (CommentImage, 7),
            (Catch, 25),
            (CatchImage, 25),
            (RoleRequest, 4),
        ):
            assert session.scalar(select(func.count()).select_from(model)) == expected
        for model in (Rating, Favorite, Follow, Comment):
            assert (
                session.scalar(select(func.count(model.location_id.distinct()))) == 20
            )
        for model in (LocationImage, UserImage, CatchImage, CommentImage):
            for image in session.scalars(select(model)):
                assert image.mime_type == "image/jpeg"
                assert image.content.startswith(b"\xff\xd8") and image.content.endswith(
                    b"\xff\xd9"
                )
                assert image.size_bytes == len(image.content)
                assert image.width > 0 and image.height > 0

        requests = dict(
            session.execute(
                select(User.email, RoleRequest.status).join(
                    RoleRequest, RoleRequest.user_id == User.id
                )
            )
            .tuples()
            .all()
        )
        assert requests == {
            "author5@demo.example.test": "approved",
            "fisher2@demo.example.test": "rejected",
            "fisher1@demo.example.test": "pending",
            "fisher3@demo.example.test": "pending",
        }
        popular = SqlAlchemyLocations(session).popular_location_ids()
        assert session.get(Location, int(popular[0])).name == "Dunav kod Zemunskog keja"
        ranking = SqlAlchemyAuthorRankings(user_database.sessions).top(5)
        assert [row["first_name"] for row in ranking] == [
            "Jelena",
            "Ana",
            "Milan",
            "Vuk",
            "Tamara",
        ]

    # Mladica is a location target only, so the catch FK cannot mask a cascading catalog delete.
    for statement in (
        delete(FishSpecies).where(FishSpecies.name == "Mladica"),
        delete(Tag).where(Tag.code == "night_fishing"),
    ):
        with pytest.raises(IntegrityError) as error:
            with user_database.sessions.begin() as session:
                session.execute(statement)
        assert error.value.orig.errno == 1451


def test_demo_collision_rolls_back_without_changing_existing_user(
    user_database, monkeypatch
):
    from db.seed.__main__ import main

    with user_database.sessions.begin() as session:
        existing = seed_admin(
            session, AdminCredentials("author2@demo.example.test", "original-password")
        )
        existing.role = "fisher"
        original_hash = existing.password_hash

    for key, value in {
        "DATABASE_URL": user_database.engine.url.render_as_string(hide_password=False),
        "APP_ENV": "test",
        "DEMO_SEED_ENABLED": "true",
        "DEMO_EMAIL_INBOX": "",
        "ADMIN_EMAIL": "admin@example.test",
        "ADMIN_PASSWORD": "test-admin-password",
        "AUTHOR_DEMO_PSWD": "test-authors",
        "FISHER_DEMO_PSWD": "test-fishers",
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError, match="already in use"):
        main()
    with user_database.sessions() as session:
        remaining = session.scalars(select(User)).one()
        assert remaining.password_hash == original_hash
        assert remaining.role == "fisher"
        assert session.scalar(select(func.count()).select_from(UserImage)) == 0
