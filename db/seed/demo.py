"""Load the opt-in demo dataset in the caller's transaction."""

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from PIL import Image, ImageDraw
from sqlalchemy import column, select, table
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash

from backend.bootstrap.demo_config import demo_account_emails, demo_account_passwords
from backend.infra.media.images import process_image
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.persistence.models import (
    Catch, CatchImage, Comment, CommentImage, Favorite, FishSpecies, Follow,
    Location, LocationImage, Rating, Tag, User, UserImage,
)
from backend.infra.security.passwords import hash_password
from db.seed import demo_data


ROLE_REQUEST = table(
    "role_requests", column("id"), column("user_id"), column("status"),
    column("decided_by"), column("decided_at"), column("rejection_reason"), column("created_at"),
)


def _illustration(water_color: str):
    canvas = Image.new("RGB", (800, 450), "#e8f1e7")
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((620, 32, 695, 107), fill="#f3c96b")
    draw.polygon(((0, 274), (180, 118), (357, 252), (544, 142), (800, 267), (800, 450), (0, 450)), fill="#526f66")
    draw.polygon(((0, 302), (212, 271), (394, 296), (587, 264), (800, 298), (800, 450), (0, 450)), fill=water_color)
    for x, y in ((68, 335), (343, 376), (557, 318), (617, 412)):
        draw.line((x, y, x + 115, y), fill="#bfdfdf", width=4)
    encoded = BytesIO()
    canvas.save(encoded, format="PNG")
    return process_image(encoded.getvalue())


def _seed_people(session: Session) -> dict[str, User]:
    addresses = demo_account_emails()
    passwords = demo_account_passwords()
    people = {}
    for key, (first, last, role) in demo_data.PEOPLE.items():
        email = addresses[key]
        user = session.scalar(select(User).where(User.email == email).with_for_update())
        if user is None:
            user = User(
                first_name=first, last_name=last, role=role, email=email,
                password_hash=hash_password(passwords[key]),
                birth_date=date(1992, 5, 14), gender="unspecified",
                country="Srbija", street="Demo ulica", street_number="1",
            )
            session.add(user)
        elif (
            user.role not in {"author", "fisher"}
            or (user.email, user.first_name, user.last_name, user.street) != (email, first, last, "Demo ulica")
        ):
            raise ValueError(f"DEMO_{key.upper()}_EMAIL belongs to another account.")
        elif not check_password_hash(user.password_hash, passwords[key]):
            user.password_hash = hash_password(passwords[key])
            user.auth_version += 1
        people[key] = user
    session.flush()
    return people


def _seed_locations(session: Session, people: dict[str, User], species, tags):
    locations = {}
    for key, scenario in demo_data.LOCATIONS.items():
        values = dict(scenario)
        author_id = people[values.pop("author")].id
        targets = [species[name] for name in values.pop("species")]
        labels = [tags[code] for code in values.pop("tags")]
        values.pop("water_color")
        location = session.scalars(
            select(Location).where(Location.author_id == author_id, Location.name == values["name"])
            .order_by(Location.id).limit(1)
        ).first()
        if location is None:
            location = Location(author_id=author_id, target_species=targets, tags=labels, **values)
            session.add(location)
        locations[key] = location
    session.flush()
    return locations


def seed_demo(session: Session, admin: User) -> None:
    people = _seed_people(session)
    species = {row.name: row for row in session.scalars(select(FishSpecies))}
    tags = {row.code: row for row in session.scalars(select(Tag))}
    locations = _seed_locations(session, people, species, tags)
    images = ImageStorage(session)
    illustrations = {
        key: _illustration(values["water_color"]) for key, values in demo_data.LOCATIONS.items()
    }

    for key, location in locations.items():
        if session.get(LocationImage, location.id) is None:
            images.store(LocationImage, location.id, illustrations[key])
    profile_image = _illustration(demo_data.PROFILE_WATER_COLOR)
    for person in people.values():
        if session.get(UserImage, person.id) is None:
            images.store(UserImage, person.id, profile_image)

    for user, spot, score in demo_data.RATINGS:
        key = (locations[spot].id, people[user].id)
        if session.get(Rating, key) is None:
            session.add(Rating(location_id=key[0], user_id=key[1], value=score))
    for model, links in ((Favorite, demo_data.FAVORITES), (Follow, demo_data.FOLLOWS)):
        for user, spot in links:
            key = (people[user].id, locations[spot].id)
            if session.get(model, key) is None:
                session.add(model(user_id=key[0], location_id=key[1]))

    for user, spot, title, body in demo_data.COMMENTS:
        owner, location = people[user].id, locations[spot].id
        comment = session.scalars(
            select(Comment).where(Comment.user_id == owner, Comment.location_id == location, Comment.title == title)
            .order_by(Comment.id).limit(1)
        ).first()
        if comment is None:
            comment = Comment(user_id=owner, location_id=location, title=title, body=body)
            session.add(comment)
            session.flush()
            images.store(CommentImage, comment.id, illustrations[spot])

    for user, spot, fish, weight, length, caught_on, with_image in demo_data.CATCHES:
        values = dict(
            user_id=people[user].id, location_id=locations[spot].id, species_id=species[fish].id,
            weight_kg=Decimal(weight), length_cm=Decimal(length), caught_on=caught_on,
        )
        if session.scalar(select(Catch.id).filter_by(**values).limit(1)) is None:
            record = Catch(**values)
            session.add(record)
            session.flush()
            if with_image:
                images.store(CatchImage, record.id, illustrations[spot])

    for key, status in demo_data.ROLE_REQUESTS.items():
        person = people[key]
        if session.scalar(select(ROLE_REQUEST.c.id).where(ROLE_REQUEST.c.user_id == person.id).limit(1)) is None:
            session.execute(ROLE_REQUEST.insert().values(
                user_id=person.id, status=status,
                decided_by=admin.id if status != "pending" else None,
                created_at=datetime(2026, 10, 1, 9),
                decided_at=datetime(2026, 10, 2, 9) if status != "pending" else None,
                rejection_reason="Demo primer odbijanja zahteva." if status == "rejected" else None,
            ))
