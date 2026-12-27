"""Shared image format and size constraints for upload consumers."""

MAX_IMAGE_MIB = 5
MAX_IMAGE_BYTES = MAX_IMAGE_MIB * 1024 * 1024
MAX_IMAGE_DIMENSION = 4096
IMAGE_FORMAT_MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}
IMAGE_MIME_TYPES = frozenset(IMAGE_FORMAT_MIME_TYPES.values())
