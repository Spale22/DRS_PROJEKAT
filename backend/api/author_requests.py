"""Authenticated user's author request submission and private history."""

from dataclasses import asdict
import re

from flask import Blueprint, abort, jsonify, request
from marshmallow import Schema

from backend.api.authentication import get_active_user, require_role
from backend.services.author_requests import AuthorRequestService, validate_pagination
from backend.services.errors import ValidationError


def request_json(item):
    result = asdict(item)
    for name in ("created_at", "decided_at"):
        value = result[name]
        result[name] = (
            value.isoformat(timespec="seconds") + "Z" if value is not None else None
        )
    return result


def author_request_blueprint(
    service: AuthorRequestService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("author_requests", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/me/author-requests")
    @require_role("fisher", "author")
    def history():
        if set(request.args) - {"page", "page_size"} or any(
            len(request.args.getlist(key)) != 1 for key in request.args
        ):
            raise ValidationError("Paginacija nije ispravna.")
        values = [request.args.get("page", "1"), request.args.get("page_size", "20")]
        if any(re.fullmatch(r"[1-9][0-9]{0,6}", value) is None for value in values):
            raise ValidationError("Paginacija nije ispravna.")
        page, page_size = map(int, values)
        validate_pagination(page, page_size)
        result = service.history(get_active_user(), page, page_size)
        return jsonify(
            items=[request_json(item) for item in result.items],
            page=result.page,
            page_size=result.page_size,
            total=result.total,
            has_pending=result.has_pending,
        )

    @blueprint.post("/me/author-requests")
    @require_role("fisher")
    def create():
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        if request.mimetype != "application/json":
            abort(415)
        if request.args:
            raise ValidationError("Slanje zahteva ne prima query parametre.")
        Schema().load(request.get_json())
        result = service.create(get_active_user())
        return jsonify(request=request_json(result)), 201

    return blueprint
