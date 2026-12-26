"""Authenticated private profile transport; no ORM access."""

from dataclasses import asdict
from datetime import date
import re

from flask import Blueprint, abort, jsonify, request
from marshmallow import Schema, fields

from backend.api.authentication import get_active_user
from backend.services.errors import ValidationError
from backend.services.profile import ProfileService


class ProfileSchema(Schema):
    first_name = fields.String()
    last_name = fields.String()
    email = fields.String()
    birth_date = fields.String()
    gender = fields.String()
    country = fields.String()
    street = fields.String()
    street_number = fields.String()


def profile_json(profile):
    result = asdict(profile)
    result["birth_date"] = profile.birth_date.isoformat()
    result["created_at"] = profile.created_at.isoformat(timespec="seconds") + "Z"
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
        changes = ProfileSchema().load(request.get_json())
        if "birth_date" in changes:
            try:
                if not re.fullmatch(
                    r"[0-9]{4}-[0-9]{2}-[0-9]{2}", changes["birth_date"]
                ):
                    raise ValueError
                changes["birth_date"] = date.fromisoformat(changes["birth_date"])
            except ValueError:
                raise ValidationError(
                    "Podaci profila nisu ispravni.",
                    {"birth_date": "Unesite ispravan datum YYYY-MM-DD."},
                ) from None
        return jsonify(user=profile_json(service.update(actor, changes)))

    return blueprint
