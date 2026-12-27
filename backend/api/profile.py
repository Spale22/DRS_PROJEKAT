"""Authenticated private profile transport; no ORM access."""

from dataclasses import asdict

from flask import Blueprint, abort, jsonify, request

from backend.api.authentication import get_active_user
from backend.api.profile_fields import ProfileFields
from backend.api.timestamps import utc_timestamp
from backend.services.profile import ProfileService


def profile_json(profile):
    result = asdict(profile)
    result["birth_date"] = profile.birth_date.isoformat()
    result["created_at"] = utc_timestamp(profile.created_at)
    return result


def profile_blueprint(
    service: ProfileService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("profile", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/me")
    def me():
        return jsonify(user=profile_json(service.read(get_active_user())))

    @blueprint.patch("/me")
    def update():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        actor = get_active_user()
        if request.mimetype != "application/json":
            abort(415)
        changes = ProfileFields(partial=True).load(request.get_json())
        return jsonify(user=profile_json(service.update(actor, changes)))

    return blueprint
