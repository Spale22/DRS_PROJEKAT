"""Profile-image persistence adapter over the shared ImageStorage."""

from typing import Callable, Generic, TypeVar

from sqlalchemy.orm import Session

from backend.infra.media.images import ImageInput
from backend.infra.persistence.image_storage import ImageStorage
from backend.infra.persistence.models import UserImage
from backend.infra.persistence.profile import profile_errors


ImageT = TypeVar("ImageT")


class SqlAlchemyUserImages(Generic[ImageT]):
    def __init__(
        self,
        session: Session,
        image_factory: Callable[[bytes, str, int, int], ImageT],
    ) -> None:
        self._storage = ImageStorage(session)
        self._image_factory = image_factory

    def read(self, user_id: str) -> ImageT | None:
        with profile_errors():
            image = self._storage.read(UserImage, int(user_id))
        if image is None:
            return None
        return self._image_factory(
            image.content,
            image.mime_type,
            image.width,
            image.height,
        )

    def store(self, user_id: str, image: ImageInput) -> None:
        with profile_errors():
            self._storage.store(UserImage, int(user_id), image)

    def delete(self, user_id: str) -> bool:
        with profile_errors():
            return self._storage.delete(UserImage, int(user_id))
