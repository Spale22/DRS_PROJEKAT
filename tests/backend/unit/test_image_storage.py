from sqlalchemy import LargeBinary, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.infra.media.images import process_image
from backend.infra.persistence.image_storage import ImageStorage


class StorageTestBase(DeclarativeBase):
    pass


class ImageRow(StorageTestBase):
    __tablename__ = "image_rows"

    owner_id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    width: Mapped[int] = mapped_column(nullable=False)
    height: Mapped[int] = mapped_column(nullable=False)


def test_storage_uses_caller_transaction_for_create_replace_and_delete():
    engine = create_engine("sqlite://")
    StorageTestBase.metadata.create_all(engine)
    first_image = process_image(_png_bytes((30, 60, 90)))
    replacement = process_image(_png_bytes((90, 60, 30)))

    with Session(engine) as session:
        storage = ImageStorage(session)
        storage.store(ImageRow, 7, first_image)
        assert len(session.new) == 1
        session.rollback()
        assert storage.read(ImageRow, 7) is None

        storage.store(ImageRow, 7, first_image)
        session.commit()
        storage.store(ImageRow, 7, replacement)
        session.rollback()
        assert storage.read(ImageRow, 7).content == first_image.content

        storage.store(ImageRow, 7, replacement)
        session.commit()
        assert storage.read(ImageRow, 7).content == replacement.content
        assert storage.delete(ImageRow, 7)
        session.rollback()
        assert storage.read(ImageRow, 7).content == replacement.content

        assert storage.delete(ImageRow, 7)
        session.commit()
        assert storage.read(ImageRow, 7) is None
        assert not storage.delete(ImageRow, 7)

    engine.dispose()


def _png_bytes(color):
    from io import BytesIO

    from PIL import Image

    output = BytesIO()
    Image.new("RGB", (4, 4), color).save(output, format="PNG")
    return output.getvalue()
