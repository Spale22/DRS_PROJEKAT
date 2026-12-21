"""Image decoding, validation, and metadata-free re-encoding."""

from dataclasses import dataclass
from io import BytesIO
import warnings
from typing import Callable, Protocol, TypeVar

from PIL import Image, ImageOps, UnidentifiedImageError

from backend.services.errors import ValidationError
from backend.services.media import (
    IMAGE_MIME_TYPES as SUPPORTED_IMAGE_MIME_TYPES,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DIMENSION,
)


IMAGE_FORMAT_MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}
IMAGE_MIME_TYPES = IMAGE_FORMAT_MIME_TYPES
ImageT = TypeVar("ImageT")


class ImageValidationError(ValidationError):
    pass


class ImageTooLargeError(ImageValidationError):
    def __init__(self) -> None:
        super().__init__(
            "Slika mora imati najviše 5 MiB.",
            {"image": "Izaberite sliku do 5 MiB."},
        )


class ImageDimensionsError(ImageValidationError):
    def __init__(self) -> None:
        super().__init__(
            "Slika nije ispravna.",
            {"image": "Dozvoljene su dimenzije do 4096 × 4096 piksela."},
        )


class ImageInput(Protocol):
    @property
    def content(self) -> bytes: ...

    @property
    def mime_type(self) -> str: ...

    @property
    def width(self) -> int: ...

    @property
    def height(self) -> int: ...


@dataclass(frozen=True)
class ProcessedImage:
    content: bytes
    mime_type: str
    width: int
    height: int

    @property
    def size_bytes(self) -> int:
        return len(self.content)


def validate_image_input(image: ImageInput) -> None:
    if not isinstance(image.content, bytes) or not image.content:
        raise ImageValidationError(
            "Slika nije ispravna.",
            {"image": "Pošaljite ispravan JPEG, PNG ili WebP fajl."},
        )
    if len(image.content) > MAX_IMAGE_BYTES:
        raise ImageTooLargeError()
    if image.mime_type not in SUPPORTED_IMAGE_MIME_TYPES:
        raise ImageValidationError(
            "Slika nije ispravna.",
            {"image": "Dozvoljeni su JPEG, PNG i WebP."},
        )
    if any(
        type(dimension) is not int
        or not 0 < dimension <= MAX_IMAGE_DIMENSION
        for dimension in (image.width, image.height)
    ):
        raise ImageDimensionsError()


def _decode_image(content: bytes) -> tuple[Image.Image, str]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as decoded:
                mime_type = IMAGE_FORMAT_MIME_TYPES.get(decoded.format or "")
                if mime_type is None or getattr(decoded, "n_frames", 1) != 1:
                    raise ImageValidationError(
                        "Slika nije ispravna.",
                        {"image": "Dozvoljeni su statični JPEG, PNG i WebP."},
                    )
                if (
                    decoded.width > MAX_IMAGE_DIMENSION
                    or decoded.height > MAX_IMAGE_DIMENSION
                ):
                    raise ImageDimensionsError()

                decoded.load()
                oriented = ImageOps.exif_transpose(decoded)
                has_alpha = (
                    "A" in oriented.getbands()
                    or "transparency" in oriented.info
                )
                normalized = oriented.convert(
                    "RGB" if mime_type == "image/jpeg" or not has_alpha else "RGBA"
                )
                clean = Image.new(normalized.mode, normalized.size)
                clean.paste(normalized)
                return clean, mime_type
    except ImageValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as error:
        raise ImageValidationError(
            "Slika nije ispravna.",
            {"image": "Dozvoljeni su ispravni JPEG, PNG i WebP fajlovi."},
        ) from error


def process_image(content: bytes) -> ProcessedImage:
    if not isinstance(content, bytes) or not content:
        raise ImageValidationError(
            "Slika nije ispravna.",
            {"image": "Pošaljite ispravan JPEG, PNG ili WebP fajl."},
        )
    if len(content) > MAX_IMAGE_BYTES:
        raise ImageTooLargeError()

    image, mime_type = _decode_image(content)
    encoded = BytesIO()
    image_format = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/webp": "WEBP",
    }[mime_type]
    quality_levels = (90, 80, 70, 60) if image_format != "PNG" else (None,)

    for quality in quality_levels:
        options: dict[str, int | bool] = {"optimize": True}
        if image_format == "WEBP":
            options["method"] = 6
        if quality is not None:
            options["quality"] = quality
        image.save(encoded, format=image_format, **options)
        if encoded.tell() <= MAX_IMAGE_BYTES:
            processed = ProcessedImage(
                encoded.getvalue(),
                mime_type,
                image.width,
                image.height,
            )
            validate_image_input(processed)
            return processed
        encoded.seek(0)
        encoded.truncate()

    raise ImageTooLargeError()


def process_image_as(
    content: bytes,
    image_factory: Callable[[bytes, str, int, int], ImageT],
) -> ImageT:
    image = process_image(content)
    return image_factory(
        image.content,
        image.mime_type,
        image.width,
        image.height,
    )
