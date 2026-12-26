"""Authenticated catch diary HTTP endpoints."""

import json
from decimal import Decimal

from flask import Blueprint, abort, current_app, jsonify, request

from backend.api.authentication import get_active_user, require_role
from backend.services.authentication import CurrentUser
from backend.services.catch_queries import CatchRecord
from backend.services.catches import CatchPage, CatchService
from backend.services.errors import ValidationError
from backend.services.fishing_config import (
    CATCH_FIRST_PAGE,
    CATCH_MAX_PAGE,
    CATCH_PAGE_SIZE,
    CATCH_WRITE_ROLES,
)
from backend.services.media import IMAGE_MIME_TYPES, MAX_IMAGE_BYTES


def _unique_object(pairs: list) -> dict:
    values = {}
    for name, value in pairs:
        if name in values:
            raise ValueError("Duplicate JSON field.")
        values[name] = value
    return values


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON number.")


def _body_and_image() -> tuple[dict, bytes | None]:
    image = None
    if request.mimetype == "application/json":
        raw = request.get_data()
    elif request.mimetype == "multipart/form-data":
        if set(request.form) != {"data"} or len(request.form.getlist("data")) != 1:
            raise ValidationError(
                "Podaci zahteva nisu ispravni.",
                {"data": "Pošaljite jedno JSON polje data."},
            )
        if set(request.files) - {"image"} or len(request.files.getlist("image")) > 1:
            raise ValidationError(
                "Slika nije ispravna.", {"image": "Pošaljite najviše jednu sliku."}
            )
        raw = request.form["data"]
        uploaded = request.files.get("image")
        if uploaded is not None:
            if uploaded.mimetype not in IMAGE_MIME_TYPES:
                raise ValidationError(
                    "Slika nije ispravna.", {"image": "Dozvoljeni su JPEG, PNG i WebP."}
                )
            image = uploaded.stream.read(MAX_IMAGE_BYTES + 1)
            if len(image) > MAX_IMAGE_BYTES:
                abort(413)
            if not image:
                raise ValidationError(
                    "Slika nije ispravna.", {"image": "Fajl slike je prazan."}
                )
    else:
        abort(415)
    try:
        payload = json.loads(
            raw,
            parse_float=Decimal,
            parse_constant=_reject_constant,
            object_pairs_hook=_unique_object,
        )
    except (ValueError, TypeError, RecursionError, ArithmeticError):
        abort(400)
    if not isinstance(payload, dict):
        raise ValidationError(
            "Podaci ulova nisu ispravni.", {"_schema": "Očekuje se JSON objekat."}
        )
    return payload, image


def _pagination() -> dict:
    if set(request.args) - {"page", "page_size"} or any(
        len(request.args.getlist(name)) != 1 for name in request.args
    ):
        raise ValidationError("Parametri liste nisu ispravni.")
    result = {}
    for name, default in (("page", CATCH_FIRST_PAGE), ("page_size", CATCH_PAGE_SIZE)):
        raw = request.args.get(name, str(default))
        if (
            not raw.isascii()
            or not raw.isdecimal()
            or len(raw) > len(str(CATCH_MAX_PAGE))
        ):
            raise ValidationError(
                "Paginacija nije ispravna.", {name: "Očekuje se pozitivan ceo broj."}
            )
        result[name] = int(raw)
    return result


def catch_json(record: CatchRecord, actor: CurrentUser) -> dict:
    owned = actor.role in CATCH_WRITE_ROLES and record.user_id == actor.id
    return {
        "id": record.id,
        "location_id": record.location_id,
        "location_name": record.location_name,
        "species_id": record.species_id,
        "species_name": record.species_name,
        "user_id": record.user_id,
        "fisher_first_name": record.fisher_first_name,
        "fisher_last_name": record.fisher_last_name,
        "weight_kg": float(record.weight_kg),
        "length_cm": float(record.length_cm),
        "caught_on": record.caught_on.isoformat(),
        "image_url": f"/api/v1/catches/{record.id}/image" if record.has_image else None,
        "can_edit": owned,
        "can_delete": owned,
    }


def _page_json(page: CatchPage, actor: CurrentUser) -> dict:
    return {
        "items": [catch_json(item, actor) for item in page.items],
        "page": page.page,
        "page_size": page.page_size,
        "total": page.total,
    }


def catches_blueprint(
    service: CatchService, allowed_origins: tuple[str, ...]
) -> Blueprint:
    blueprint = Blueprint("catches", __name__)

    @blueprint.after_request
    def private_responses(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def check_origin() -> None:
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)

    @blueprint.get("/locations/<location_id>/catches")
    def location_catches(location_id: str):
        actor = get_active_user()
        page = service.list_location(actor, location_id, **_pagination())
        return jsonify(_page_json(page, actor))

    @blueprint.get("/locations/<location_id>/catches/record")
    def location_record(location_id: str):
        actor = get_active_user()
        record = service.record(actor, location_id)
        return jsonify(record=None if record is None else catch_json(record, actor))

    @blueprint.get("/me/catches")
    @require_role(*CATCH_WRITE_ROLES)
    def my_catches():
        actor = get_active_user()
        return jsonify(_page_json(service.list_mine(actor, **_pagination()), actor))

    @blueprint.post("/locations/<location_id>/catches")
    @require_role(*CATCH_WRITE_ROLES)
    def create_catch(location_id: str):
        check_origin()
        values, image = _body_and_image()
        actor = get_active_user()
        return jsonify(
            catch=catch_json(service.create(actor, location_id, values, image), actor)
        ), 201

    @blueprint.patch("/catches/<catch_id>")
    @require_role(*CATCH_WRITE_ROLES)
    def update_catch(catch_id: str):
        check_origin()
        values, image = _body_and_image()
        actor = get_active_user()
        return jsonify(
            catch=catch_json(service.update(actor, catch_id, values, image), actor)
        )

    @blueprint.delete("/catches/<catch_id>")
    @require_role(*CATCH_WRITE_ROLES)
    def delete_catch(catch_id: str):
        check_origin()
        if request.args or request.get_data():
            raise ValidationError("Brisanje ne zahteva dodatne podatke.")
        service.delete(get_active_user(), catch_id)
        return current_app.response_class(status=204)

    @blueprint.get("/catches/<catch_id>/image")
    def catch_image(catch_id: str):
        image = service.read_image(get_active_user(), catch_id)
        return current_app.response_class(image.content, content_type=image.mime_type)

    return blueprint
