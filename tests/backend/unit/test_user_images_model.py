from dataclasses import dataclass
from io import BytesIO

from PIL import Image
from sqlalchemy import LargeBinary, String, create_engine
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.infra.media.images import process_image
from backend.infra.persistence.models import UserImage
from backend.infra.persistence.user_images import SqlAlchemyUserImages


class SQLiteImageBase(DeclarativeBase):
    pass


class SQLiteUserImage(SQLiteImageBase):
    __tablename__ = "test_user_image_rows"

    owner_id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    width: Mapped[int] = mapped_column(nullable=False)
    height: Mapped[int] = mapped_column(nullable=False)


def test_user_image_uses_unsigned_user_primary_key_and_cascading_foreign_key():
    table = UserImage.__table__
    owner_id = table.c.owner_id
    foreign_key = next(iter(owner_id.foreign_keys))

    assert owner_id.primary_key
    assert isinstance(owner_id.type, mysql.BIGINT)
    assert owner_id.type.unsigned
    assert foreign_key.target_fullname == "users.id"
    assert foreign_key.ondelete == "CASCADE"
    assert isinstance(table.c.content.type, mysql.MEDIUMBLOB)
    assert table.c.size_bytes.type.unsigned
    assert table.c.width.type.unsigned
    assert table.c.height.type.unsigned
    assert {column.name for column in table.columns} == {
        "owner_id",
        "content",
        "mime_type",
        "size_bytes",
        "width",
        "height",
    }


@dataclass(frozen=True)
class ProfileImage:
    content: bytes
    mime_type: str
    width: int
    height: int


def test_user_image_adapter_uses_session_and_returns_the_callers_image_type(monkeypatch):
    monkeypatch.setattr(
        "backend.infra.persistence.user_images.UserImage",
        SQLiteUserImage,
    )
    engine = create_engine("sqlite://")
    SQLiteImageBase.metadata.create_all(engine)
    output = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(output, format="PNG")
    processed = process_image(output.getvalue())

    with Session(engine) as session:
        adapter = SqlAlchemyUserImages(session, ProfileImage)

        adapter.store("42", processed)
        assert len(session.new) == 1
        session.commit()

        assert adapter.read("42") == ProfileImage(
            processed.content,
            processed.mime_type,
            processed.width,
            processed.height,
        )
        assert adapter.delete("42")
        session.commit()
        assert adapter.read("42") is None

    engine.dispose()
