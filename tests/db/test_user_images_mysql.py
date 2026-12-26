from dataclasses import dataclass
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import inspect
from sqlalchemy.dialects.mysql import BIGINT, MEDIUMBLOB

from backend.infra.media.images import process_image
from backend.infra.persistence.models import User, UserImage
from backend.infra.persistence.user_images import SqlAlchemyUserImages

from test_users import profile

pytestmark = pytest.mark.mysql_only


@dataclass(frozen=True)
class ProfileImage:
    content: bytes
    mime_type: str
    width: int
    height: int


def test_user_image_storage_obeys_caller_transactions_and_cascades_with_user(
    user_database,
):
    inspector = inspect(user_database.engine)
    columns = {
        column["name"]: column["type"]
        for column in inspector.get_columns("user_images")
    }
    assert set(columns) == {
        "owner_id",
        "content",
        "mime_type",
        "size_bytes",
        "width",
        "height",
    }
    assert inspector.get_pk_constraint("user_images")["constrained_columns"] == [
        "owner_id"
    ]
    assert isinstance(columns["owner_id"], BIGINT)
    assert isinstance(columns["content"], MEDIUMBLOB)
    for name in ("owner_id", "size_bytes", "width", "height"):
        assert columns[name].unsigned
    (foreign_key,) = inspector.get_foreign_keys("user_images")
    assert foreign_key["constrained_columns"] == ["owner_id"]
    assert foreign_key["referred_table"] == "users"
    assert foreign_key["referred_columns"] == ["id"]
    assert foreign_key["options"]["ondelete"] == "CASCADE"

    table = UserImage.__table__
    assert set(table.c.keys()) == set(columns)
    assert list(table.primary_key.columns.keys()) == ["owner_id"]
    assert isinstance(table.c.owner_id.type, BIGINT)
    assert isinstance(table.c.content.type, MEDIUMBLOB)
    for name in ("owner_id", "size_bytes", "width", "height"):
        assert table.c[name].type.unsigned
    (mapped_fk,) = table.c.owner_id.foreign_keys
    assert mapped_fk.target_fullname == "users.id"
    assert mapped_fk.ondelete == "CASCADE"

    with user_database.sessions.begin() as session:
        user = User(**profile())
        session.add(user)
        session.flush()
        user_id = user.id

    owner = str(user_id)
    original = process_image(_small_png("blue"))
    replacement = process_image(_small_png("red"))
    expected = ProfileImage(
        original.content, original.mime_type, original.width, original.height
    )
    expected_replacement = ProfileImage(
        replacement.content,
        replacement.mime_type,
        replacement.width,
        replacement.height,
    )
    with user_database.sessions() as session:
        images = SqlAlchemyUserImages(session, ProfileImage)

        images.store(owner, original)
        assert len(session.new) == 1
        session.flush()
        session.rollback()
        assert images.read(owner) is None

        images.store(owner, original)
        session.commit()
        assert images.read(owner) == expected
        assert session.get(UserImage, user_id).size_bytes == len(original.content)

        images.store(owner, replacement)
        session.flush()
        session.rollback()
        assert images.read(owner) == expected

        images.store(owner, replacement)
        session.commit()
        assert images.read(owner) == expected_replacement

        assert images.delete(owner)
        session.flush()
        session.rollback()
        assert images.read(owner) == expected_replacement

        assert images.delete(owner)
        session.commit()
        assert images.read(owner) is None
        assert not images.delete(owner)

        images.store(owner, original)
        session.commit()

    with user_database.sessions.begin() as session:
        session.delete(session.get(User, user_id))

    with user_database.sessions() as session:
        assert SqlAlchemyUserImages(session, ProfileImage).read(owner) is None


def _small_png(color):
    output = BytesIO()
    Image.new("RGB", (8, 8), color).save(output, format="PNG")
    return output.getvalue()
