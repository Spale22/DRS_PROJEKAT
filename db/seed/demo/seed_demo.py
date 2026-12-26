"""Load the fixed demo records in the administrator seed's transaction."""

from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash

from backend.bootstrap.demo_config import demo_account_passwords, demo_inbox
from backend.infra.media.images import process_image
from backend.infra.persistence.image_storage import ImageStorage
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
from backend.infra.security.passwords import hash_password


DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parents[2]


@lru_cache(maxsize=20)
def _image(reference: str):
    path = (ROOT / reference).resolve()
    if not path.is_relative_to(DEMO / "assets"):
        raise ValueError("Invalid demo image path.")
    return process_image(path.read_bytes())


def _people(session: Session, records: dict) -> dict[str, User]:
    passwords = demo_account_passwords()
    people = {}
    for key, record in records.items():
        values = record.copy()
        image = values.pop("image")
        password = passwords[values["role"]]
        created = datetime.fromisoformat(values.pop("created_at"))
        values["birth_date"] = date.fromisoformat(values["birth_date"])
        user = session.scalar(
            select(User).filter_by(email=values["email"]).with_for_update()
        )
        if user is None:
            user = User(
                **values,
                created_at=created,
                updated_at=created,
                password_hash=hash_password(password),
            )
            session.add(user)
            session.flush()
            ImageStorage(session).store(UserImage, user.id, _image(image))
        elif (
            user.created_at != created
            or user.role == "admin"
            or user.email != values["email"]
        ):
            raise ValueError(f"Demo login {key} is already in use by another account.")
        elif not check_password_hash(user.password_hash, password):
            user.password_hash = hash_password(password)
            user.auth_version += 1
        people[key] = user
    return people


def seed_demo(session: Session, admin: User) -> None:
    demo_inbox()  # Validate routing before committing any demo accounts.
    data = json.loads(
        (DEMO / "dataset.json").read_text(encoding="utf-8"), parse_float=Decimal
    )
    people = _people(session, data["people"])
    species = {row.name: row for row in session.scalars(select(FishSpecies))}
    for name in data["additional_species"]:
        if name not in species:
            species[name] = FishSpecies(name=name)
            session.add(species[name])
    tags = {row.code: row for row in session.scalars(select(Tag))}
    images = ImageStorage(session)
    locations = {}
    # Fixed creation times identify seeded rows even after edits to titles or measurements.
    for key, record in data["locations"].items():
        values = record.copy()
        author = people[values.pop("author")]
        created = datetime.fromisoformat(values.pop("created_at"))
        location = session.scalar(
            select(Location).filter_by(author_id=author.id, created_at=created)
        )
        if location is None:
            image = values.pop("image")
            targets = [species[name] for name in values.pop("species")]
            labels = [tags[code] for code in values.pop("tags")]
            location = Location(
                **values,
                author_id=author.id,
                target_species=targets,
                tags=labels,
                created_at=created,
                updated_at=created,
            )
            session.add(location)
            session.flush()
            images.store(LocationImage, location.id, _image(image))
        locations[key] = location.id

    for model, collection in (
        (Rating, "ratings"),
        (Favorite, "favorites"),
        (Follow, "follows"),
    ):
        for record in data[collection]:
            link = dict(
                user_id=people[record["user"]].id,
                location_id=locations[record["location"]],
            )
            if session.get(model, link) is None:
                created = datetime.fromisoformat(record["created_at"])
                if model is Rating:
                    link.update(value=record["value"], updated_at=created)
                session.add(model(**link, created_at=created))

    for model, media, collection in (
        (Comment, CommentImage, "comments"),
        (Catch, CatchImage, "catches"),
    ):
        for record in data[collection]:
            values = record.copy()
            created = datetime.fromisoformat(values.pop("created_at"))
            identity = dict(
                user_id=people[values.pop("user")].id,
                location_id=locations[values.pop("location")],
                created_at=created,
            )
            if session.scalar(select(model.id).filter_by(**identity)) is not None:
                continue
            image = values.pop("image", None)
            if model is Catch:
                values["species_id"] = species[values.pop("species")].id
                values["caught_on"] = date.fromisoformat(values["caught_on"])
                values["updated_at"] = created
            row = model(**identity, **values)
            session.add(row)
            if image:
                session.flush()
                images.store(media, row.id, _image(image))

    for request in data["applications"]:
        user_id = people[request["user"]].id
        if (
            session.scalar(select(RoleRequest.id).filter_by(user_id=user_id).limit(1))
            is None
        ):
            decided = request.get("decided_at")
            session.add(
                RoleRequest(
                    user_id=user_id,
                    status=request["status"],
                    created_at=datetime.fromisoformat(request["created_at"]),
                    decided_at=datetime.fromisoformat(decided) if decided else None,
                    decided_by=admin.id if decided else None,
                    rejection_reason=request.get("rejection_reason"),
                )
            )
