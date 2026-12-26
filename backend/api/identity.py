"""Anonymous registration transport; authentication is composed separately."""

from dataclasses import asdict
from datetime import date
import re

from flask import Blueprint, abort, jsonify, request
from marshmallow import Schema, fields, pre_load

from backend.domain.users import RegistrationData
from backend.services.errors import ValidationError
from backend.services.identity import RegistrationService


class RegistrationSchema(Schema):
    first_name = fields.String(required=True)
    last_name = fields.String(required=True)
    email = fields.Email(required=True)
    birth_date = fields.String(required=True)
    gender = fields.String(required=True)
    country = fields.String(required=True)
    street = fields.String(required=True)
    street_number = fields.String(required=True)
    password = fields.String(required=True)

    @pre_load
    def normalize_email_input(self, data, **_kwargs):
        if isinstance(data, dict) and isinstance(data.get("email"), str):
            return {**data, "email": data["email"].strip().lower()}
        return data


def identity_blueprint(
    service: RegistrationService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("identity", __name__, url_prefix="/auth")

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.post("/register")
    def register():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        if request.mimetype != "application/json":
            abort(415)
        payload = RegistrationSchema().load(request.get_json())
        try:
            value = payload["birth_date"]
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError
            payload["birth_date"] = date.fromisoformat(value)
        except ValueError:
            raise ValidationError(
                "Podaci za registraciju nisu ispravni.",
                {"birth_date": "Unesite ispravan datum u obliku YYYY-MM-DD."},
            ) from None
        user = service.register(RegistrationData(**payload))
        response = jsonify(asdict(user))
        response.status_code = 201
        return response

    return blueprint
