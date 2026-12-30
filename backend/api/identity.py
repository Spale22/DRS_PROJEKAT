"""Anonymous registration transport; authentication is composed separately."""

from dataclasses import asdict

from flask import Blueprint, abort, jsonify, request
from marshmallow import fields

from backend.api.profile_fields import ProfileFields
from backend.api.authentication import _client_ip
from backend.domain.users import RegistrationData
from backend.services.identity import RegistrationService


class RegistrationSchema(ProfileFields):
    password = fields.String(required=True)

    invalid_payload = "Podaci za registraciju nisu ispravni."
    invalid_date = "Unesite ispravan datum u obliku YYYY-MM-DD."


def identity_blueprint(
    service: RegistrationService,
    allowed_origins: tuple[str, ...],
    trusted_proxy_cidrs: tuple[str, ...] = (),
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
        user = service.register(
            RegistrationData(**payload),
            client_ip=_client_ip(trusted_proxy_cidrs),
        )
        response = jsonify(asdict(user))
        response.status_code = 201
        return response

    return blueprint
