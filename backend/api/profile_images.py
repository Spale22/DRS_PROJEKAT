"""Profile image transport. No image decoder or persistent storage is implemented here."""

from flask import Blueprint, abort, current_app, jsonify, request

from backend.api.authentication import get_active_user, require_role
from backend.services.errors import ValidationError
from backend.services.media import IMAGE_MIME_TYPES, MAX_IMAGE_BYTES
from backend.services.profile_images import ProfileImageService


def profile_image_blueprint(
    service: ProfileImageService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("profile_images", __name__)

    @blueprint.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def check_origin():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)

    @blueprint.get("/users/<user_id>/image")
    def read(user_id):
        image = service.read(get_active_user(), user_id)
        return current_app.response_class(image.content, content_type=image.mime_type)

    @blueprint.put("/me/image")
    @require_role("fisher", "author")
    def store():
        check_origin()
        if request.mimetype != "multipart/form-data":
            abort(415)
        if (
            request.form
            or set(request.files) != {"image"}
            or len(request.files.getlist("image")) != 1
        ):
            raise ValidationError(
                "Pošaljite samo jednu sliku.", {"image": "Očekuje se samo polje image."}
            )
        upload = request.files["image"]
        if upload.mimetype not in IMAGE_MIME_TYPES:
            raise ValidationError(
                "Slika nije ispravna.", {"image": "Dozvoljeni su JPEG, PNG i WebP."}
            )
        content = upload.stream.read(MAX_IMAGE_BYTES + 1)
        if len(content) > MAX_IMAGE_BYTES:
            abort(413)
        actor = get_active_user()
        service.store(actor, content)
        return jsonify(image_url=f"/api/v1/users/{actor.id}/image")

    @blueprint.delete("/me/image")
    @require_role("fisher", "author")
    def delete():
        check_origin()
        if request.content_length or request.get_data():
            raise ValidationError("Brisanje slike ne prima dodatna polja.")
        service.delete(get_active_user())
        return jsonify(image_url=None)

    return blueprint
