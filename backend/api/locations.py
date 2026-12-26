"""HTTP transport and validation for locations and interactions."""

from datetime import datetime, timezone
import json

from flask import Blueprint, abort, current_app, jsonify, request
from marshmallow import (
    RAISE,
    Schema,
    ValidationError as MarshmallowValidationError,
    fields,
)
from marshmallow.validate import OneOf

from backend.api.authentication import get_active_user, require_role
from backend.services.media import IMAGE_MIME_TYPES, MAX_IMAGE_BYTES
from backend.services.errors import ValidationError
from backend.services.locations import (
    CatalogItem,
    CommentPage,
    LocationComment,
    LocationPage,
    LocationService,
    LocationSummary,
    MAX_PAGE,
)


TAG_CODES = ("night_fishing", "free", "child_friendly", "permit_required")
DIFFICULTIES = ("beginner", "intermediate", "advanced")


class LocationSchema(Schema):
    class Meta:
        unknown = RAISE

    name = fields.String(required=True)
    latitude = fields.Decimal(required=True, as_string=True)
    longitude = fields.Decimal(required=True, as_string=True)
    water_type = fields.String(required=True)
    target_species_ids = fields.List(fields.Integer(strict=True), required=True)
    recommended_season = fields.String(required=True)
    recommended_time_of_day = fields.String(required=True)
    duration_minutes = fields.Integer(required=True, strict=True)
    difficulty = fields.String(required=True, validate=OneOf(DIFFICULTIES))
    recommended_fisher_count = fields.Integer(required=True, strict=True)
    equipment_bait = fields.String(required=True)
    technique_steps = fields.String(required=True)
    tag_codes = fields.List(fields.String(validate=OneOf(TAG_CODES)), required=True)


class RatingSchema(Schema):
    class Meta:
        unknown = RAISE

    score = fields.Integer(required=True, strict=True)


class CommentSchema(Schema):
    class Meta:
        unknown = RAISE

    title = fields.String(required=True)
    body = fields.String(required=True)


def utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _catalog_json(item: CatalogItem) -> dict:
    result = {"id": item.id, "name": item.name}
    if item.code is not None:
        result["code"] = item.code
    return result


def location_json(location: LocationSummary) -> dict:
    return {
        "id": location.id,
        "author_id": location.author_id,
        "author_name": location.author_name,
        "name": location.name,
        "latitude": float(location.latitude),
        "longitude": float(location.longitude),
        "water_type": location.water_type,
        "target_species": [_catalog_json(item) for item in location.target_species],
        "recommended_season": location.recommended_season,
        "recommended_time_of_day": location.recommended_time_of_day,
        "duration_minutes": location.duration_minutes,
        "difficulty": location.difficulty,
        "recommended_fisher_count": location.recommended_fisher_count,
        "equipment_bait": location.equipment_bait,
        "technique_steps": location.technique_steps,
        "tags": [_catalog_json(item) for item in location.tags],
        "average_rating": location.average_rating,
        "rating_count": location.rating_count,
        "favorite_count": location.favorite_count,
        "comment_count": location.comment_count,
        "my_rating": location.my_rating,
        "is_favorite": location.is_favorite,
        "is_following": location.is_following,
        "has_image": location.has_image,
        "image_url": f"/api/v1/locations/{location.id}/image"
        if location.has_image
        else None,
        "created_at": utc_timestamp(location.created_at),
        "updated_at": utc_timestamp(location.updated_at),
        "can_edit": location.can_edit,
        "can_delete": location.can_delete,
        "can_rate": location.can_rate,
    }


def comment_json(comment: LocationComment) -> dict:
    return {
        "id": comment.id,
        "user_id": comment.user_id,
        "author_name": comment.author_name,
        "title": comment.title,
        "body": comment.body,
        "created_at": utc_timestamp(comment.created_at),
        "has_image": comment.has_image,
        "image_url": f"/api/v1/comments/{comment.id}/image"
        if comment.has_image
        else None,
    }


def _page_json(page: LocationPage | CommentPage, item_json) -> dict:
    return {
        "items": [item_json(item) for item in page.items],
        "page": page.page,
        "page_size": page.page_size,
        "total": page.total,
    }


def page_number(name: str, default: int) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal():
        raise ValidationError(
            "Paginacija nije ispravna.",
            {name: "Vrednost mora biti pozitivan ceo broj."},
        )
    digits = raw.lstrip("0") or "0"
    if len(digits) > len(str(MAX_PAGE)):
        raise ValidationError(
            "Paginacija nije ispravna.", {name: "Vrednost je prevelika."}
        )
    return int(digits)


def _payload(schema: Schema) -> dict:
    if request.mimetype == "application/json":
        payload = request.get_json()
    elif request.mimetype == "multipart/form-data":
        if set(request.form) != {"data"}:
            raise ValidationError(
                "Podaci zahteva nisu ispravni.",
                {"data": "Multipart zahtev mora sadržati JSON polje data."},
            )
        try:
            payload = json.loads(request.form["data"])
        except (TypeError, ValueError):
            raise ValidationError(
                "Podaci zahteva nisu ispravni.",
                {"data": "Polje data mora sadržati validan JSON objekat."},
            ) from None
    else:
        abort(415)
    if not isinstance(payload, dict):
        raise ValidationError(
            "Podaci zahteva nisu ispravni.", {"_schema": "Očekuje se JSON objekat."}
        )
    try:
        return schema.load(payload)
    except MarshmallowValidationError as error:
        fields = {
            key: "; ".join(value) if isinstance(value, list) else str(value)
            for key, value in error.messages.items()
        }
        raise ValidationError("Podaci zahteva nisu ispravni.", fields) from None


def _upload(name: str, *, required: bool) -> bytes | None:
    if request.mimetype != "multipart/form-data":
        if required:
            raise ValidationError(
                "Slika lokacije je obavezna.", {"image": "Dodajte sliku lokacije."}
            )
        return None
    if request.form and set(request.form) != {"data"}:
        raise ValidationError(
            "Podaci zahteva nisu ispravni.", {"data": "Nepoznato multipart polje."}
        )
    file_names = set(request.files)
    if file_names - {name} or len(request.files.getlist(name)) > 1:
        raise ValidationError(
            "Slika nije ispravna.", {name: "Pošaljite najviše jednu sliku."}
        )
    uploaded = request.files.get(name)
    if uploaded is None:
        if required:
            raise ValidationError(
                "Slika lokacije je obavezna.", {"image": "Dodajte sliku lokacije."}
            )
        return None
    if uploaded.mimetype not in IMAGE_MIME_TYPES:
        raise ValidationError(
            "Slika nije ispravna.",
            {name: "Dozvoljeni su JPEG, PNG i WebP formati."},
        )
    content = uploaded.stream.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        abort(413)
    if not content:
        raise ValidationError("Slika nije ispravna.", {name: "Fajl slike je prazan."})
    return content


def locations_blueprint(service: LocationService) -> Blueprint:
    blueprint = Blueprint("locations", __name__)

    @blueprint.after_request
    def private_responses(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @blueprint.get("/fish-species")
    def fish_species():
        species, _ = service.catalogs(get_active_user())
        return jsonify(items=[_catalog_json(item) for item in species])

    @blueprint.get("/tags")
    def tags():
        _, tag_items = service.catalogs(get_active_user())
        return jsonify(items=[_catalog_json(item) for item in tag_items])

    @blueprint.get("/locations")
    def list_locations():
        result = service.list_locations(
            get_active_user(),
            page=page_number("page", 1),
            page_size=page_number("page_size", 20),
            search=request.args.get("search"),
            water_type=request.args.get("water_type"),
        )
        return jsonify(_page_json(result, location_json))

    @blueprint.get("/locations/popular")
    def popular_locations():
        items = service.popular_locations(get_active_user())
        return jsonify(
            items=[location_json(item) for item in items],
            page=1,
            page_size=20,
            total=len(items),
        )

    @blueprint.get("/me/favorites")
    def favorites():
        result = service.favorites(
            get_active_user(),
            page=page_number("page", 1),
            page_size=page_number("page_size", 20),
            search=request.args.get("search"),
            water_type=request.args.get("water_type"),
        )
        return jsonify(_page_json(result, location_json))

    @blueprint.get("/me/following")
    def followed_locations():
        result = service.followed_locations(
            get_active_user(),
            page=page_number("page", 1),
            page_size=page_number("page_size", 20),
            search=request.args.get("search"),
            water_type=request.args.get("water_type"),
        )
        return jsonify(_page_json(result, location_json))

    @blueprint.post("/locations")
    @require_role("author")
    def create_location():
        values = _payload(LocationSchema())
        image = _upload("image", required=True)
        location = service.create_location(get_active_user(), values, image)
        return jsonify(location=location_json(location)), 201

    @blueprint.get("/locations/<location_id>")
    def get_location(location_id: str):
        location = service.get_location(get_active_user(), location_id)
        return jsonify(location=location_json(location))

    @blueprint.patch("/locations/<location_id>")
    @require_role("author")
    def update_location(location_id: str):
        changes = _payload(LocationSchema(partial=True))
        image = _upload("image", required=False)
        location = service.update_location(
            get_active_user(), location_id, changes, image
        )
        return jsonify(location=location_json(location))

    @blueprint.delete("/locations/<location_id>")
    @require_role("author", "admin")
    def delete_location(location_id: str):
        service.delete_location(get_active_user(), location_id)
        return current_app.response_class(status=204)

    @blueprint.get("/locations/<location_id>/image")
    def location_image(location_id: str):
        image = service.read_location_image(get_active_user(), location_id)
        return current_app.response_class(image.content, content_type=image.mime_type)

    @blueprint.put("/locations/<location_id>/rating")
    @require_role("fisher", "author")
    def rating(location_id: str):
        payload = _payload(RatingSchema())
        location = service.rate_location(
            get_active_user(), location_id, payload["score"]
        )
        return jsonify(location=location_json(location))

    @blueprint.put("/locations/<location_id>/favorite")
    @require_role("fisher", "author")
    def add_favorite(location_id: str):
        location = service.set_favorite(get_active_user(), location_id, True)
        return jsonify(location=location_json(location))

    @blueprint.delete("/locations/<location_id>/favorite")
    @require_role("fisher", "author")
    def remove_favorite(location_id: str):
        location = service.set_favorite(get_active_user(), location_id, False)
        return jsonify(location=location_json(location))

    @blueprint.put("/locations/<location_id>/follow")
    @require_role("fisher", "author")
    def follow(location_id: str):
        location = service.set_follow(get_active_user(), location_id, True)
        return jsonify(location=location_json(location))

    @blueprint.delete("/locations/<location_id>/follow")
    @require_role("fisher", "author")
    def unfollow(location_id: str):
        location = service.set_follow(get_active_user(), location_id, False)
        return jsonify(location=location_json(location))

    @blueprint.get("/locations/<location_id>/comments")
    def comments(location_id: str):
        result = service.list_comments(
            get_active_user(),
            location_id,
            page=page_number("page", 1),
            page_size=page_number("page_size", 20),
        )
        return jsonify(_page_json(result, comment_json))

    @blueprint.post("/locations/<location_id>/comments")
    @require_role("fisher", "author")
    def create_comment(location_id: str):
        payload = _payload(CommentSchema())
        image = _upload("image", required=False)
        comment, email_job_id, email_expected = service.create_comment(
            get_active_user(),
            location_id,
            payload["title"],
            payload["body"],
            image,
        )
        return jsonify(
            comment=comment_json(comment),
            email_queued=email_job_id is not None,
            email_expected=email_expected,
        ), 201

    @blueprint.get("/comments/<comment_id>/image")
    def comment_image(comment_id: str):
        image = service.read_comment_image(get_active_user(), comment_id)
        return current_app.response_class(image.content, content_type=image.mime_type)

    return blueprint
