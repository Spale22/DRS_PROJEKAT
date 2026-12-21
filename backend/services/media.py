"""Shared image format and size constraints for upload consumers."""

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_DIMENSION = 4096
IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
