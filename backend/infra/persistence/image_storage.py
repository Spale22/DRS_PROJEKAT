"""Session-bound storage for image rows with a common image-column contract."""

from typing import Protocol, TypeVar

from sqlalchemy.orm import Session

from backend.infra.media.images import ImageInput, ProcessedImage, validate_image_input
from backend.services.resource_ids import is_resource_number


class ImageRow(Protocol):
    owner_id: int
    content: bytes
    mime_type: str
    size_bytes: int
    width: int
    height: int


ImageRowT = TypeVar("ImageRowT", bound=ImageRow)


class ImageStorage:
    def __init__(self, session: Session) -> None:
        self._session = session

    def read(self, model: type[ImageRowT], owner_id: int) -> ProcessedImage | None:
        self._validate_owner_id(owner_id)
        row = self._session.get(model, owner_id)
        if row is None:
            return None
        return ProcessedImage(
            row.content,
            row.mime_type,
            row.width,
            row.height,
        )

    def store(self, model: type[ImageRowT], owner_id: int, image: ImageInput) -> None:
        self._validate_owner_id(owner_id)
        validate_image_input(image)
        row = self._session.get(model, owner_id)
        if row is None:
            row = model()
            row.owner_id = owner_id
            self._session.add(row)
        row.content = image.content
        row.mime_type = image.mime_type
        row.size_bytes = len(image.content)
        row.width = image.width
        row.height = image.height

    def delete(self, model: type[ImageRowT], owner_id: int) -> bool:
        self._validate_owner_id(owner_id)
        row = self._session.get(model, owner_id)
        if row is None:
            return False
        self._session.delete(row)
        return True

    @staticmethod
    def _validate_owner_id(owner_id: int) -> None:
        if not is_resource_number(owner_id):
            raise ValueError("owner_id must be a positive BIGINT UNSIGNED value.")
