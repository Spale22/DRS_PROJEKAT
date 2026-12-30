"""Shared bounded image upload handling for Flask multipart routes."""

from flask import abort

from backend.services.errors import ValidationError
from backend.services.media import IMAGE_MIME_TYPES, MAX_IMAGE_BYTES


def read_bounded_image(upload, field_name: str = "image") -> bytes | None:
    if upload is None:
        return None
    if upload.mimetype not in IMAGE_MIME_TYPES:
        raise ValidationError(
            "Slika nije ispravna.",
            {field_name: "Dozvoljeni su JPEG, PNG i WebP."},
        )
    content = upload.stream.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        abort(413)
    if not content:
        raise ValidationError(
            "Slika nije ispravna.",
            {field_name: "Fajl slike je prazan."},
        )
    return content
