"""Change only the authenticated account's password and clear its cookies."""

from flask import Blueprint, abort, current_app, request
from marshmallow import Schema, fields

from backend.api.authentication import get_active_user
from backend.services.passwords import PasswordService


class PasswordSchema(Schema):
    current_password = fields.String(required=True)
    new_password = fields.String(required=True)


def password_blueprint(
    service: PasswordService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("passwords", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.post("/me/password")
    def change():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        actor = get_active_user()
        if request.mimetype != "application/json":
            abort(415)
        payload = PasswordSchema().load(request.get_json())
        service.change(actor, **payload)
        response = current_app.response_class(status=204)
        current_app.extensions["authentication"].cookies.clear(response)
        return response

    return blueprint
