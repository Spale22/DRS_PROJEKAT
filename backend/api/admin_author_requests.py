"""Admin-only author request queries and decisions; no persistence in routes."""

import re

from flask import Blueprint, abort, jsonify, request
from marshmallow import Schema, fields

from backend.api.authentication import get_active_user, require_role
from backend.api.author_requests import request_json
from backend.services.errors import NotFound, ValidationError


class DecisionSchema(Schema):
    decision = fields.String(required=True)
    reason = fields.String(allow_none=True)


def admin_author_request_blueprint(service, allowed_origins):
    blueprint = Blueprint("admin_author_requests", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/admin/author-requests")
    @require_role("admin")
    def list_requests():
        if set(request.args) - {"page", "page_size", "status"} or any(
            len(request.args.getlist(key)) != 1 for key in request.args
        ):
            raise ValidationError("Parametri liste nisu ispravni.")
        values = [request.args.get("page", "1"), request.args.get("page_size", "20")]
        if any(re.fullmatch(r"[1-9][0-9]{0,6}", value) is None for value in values):
            raise ValidationError("Paginacija nije ispravna.")
        result = service.list(
            get_active_user(), request.args.get("status", "pending"), *map(int, values)
        )
        return jsonify(
            items=[request_json(item) for item in result.items],
            page=result.page,
            page_size=result.page_size,
            total=result.total,
        )

    @blueprint.post("/admin/author-requests/<request_id>/decision")
    @require_role("admin")
    def decide(request_id):
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        if request.mimetype != "application/json":
            abort(415)
        if request.args:
            raise ValidationError("Odluka ne prima query parametre.")
        if (
            re.fullmatch(r"[1-9][0-9]{0,19}", request_id) is None
            or int(request_id) > 2**64 - 1
        ):
            raise NotFound("Zahtev za autora nije pronađen.")
        values = DecisionSchema().load(request.get_json())
        result = service.decide(
            get_active_user(), request_id, values["decision"], values.get("reason")
        )
        return jsonify(
            request=request_json(result.request), email_queued=result.email_queued
        )

    return blueprint
