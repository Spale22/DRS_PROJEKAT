from sqlalchemy import inspect

from backend.infra.media.images import process_image
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.persistence.models import User, UserImage

from test_users import profile


def test_user_images_migration_and_storage_cascade_with_user(user_database):
    columns = {
        column["name"]: column
        for column in inspect(user_database.engine).get_columns("user_images")
    }
    assert columns["owner_id"]["type"].unsigned
    assert columns["size_bytes"]["type"].unsigned
    assert columns["width"]["type"].unsigned
    assert columns["height"]["type"].unsigned
    foreign_key = inspect(user_database.engine).get_foreign_keys("user_images")[0]
    assert foreign_key["constrained_columns"] == ["owner_id"]
    assert foreign_key["referred_table"] == "users"
    assert foreign_key["options"]["ondelete"] == "CASCADE"

    with user_database.sessions.begin() as session:
        user = User(**profile())
        session.add(user)
        session.flush()
        user_id = user.id

    with user_database.sessions.begin() as session:
        ImageStorage(session).store(
            UserImage,
            user_id,
            process_image(_small_png()),
        )

    with user_database.sessions() as session:
        assert session.get(UserImage, user_id).size_bytes > 0

    with user_database.sessions.begin() as session:
        session.delete(session.get(User, user_id))

    with user_database.sessions() as session:
        assert session.get(UserImage, user_id) is None


def _small_png():
    from io import BytesIO

    from PIL import Image

    output = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(output, format="PNG")
    return output.getvalue()
