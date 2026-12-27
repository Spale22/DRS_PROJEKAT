"""Authenticated, allowlisted public author response."""

from flask import Blueprint, jsonify

from backend.api.authentication import get_active_user
from backend.api.pagination import page_number
from backend.api.timestamps import utc_timestamp
from backend.services.author_profiles import AuthorProfile, AuthorProfiles
from backend.services.pagination import DEFAULT_PAGE_SIZE


def profile_json(profile: AuthorProfile) -> dict:
    author = profile.author
    record = profile.largest_catch
    return {
        "id": author.id,
        "first_name": author.first_name,
        "last_name": author.last_name,
        "created_at": utc_timestamp(author.created_at),
        "image_url": f"/api/v1/users/{author.id}/image" if author.has_image else None,
        "average_rating": author.average_rating,
        "largest_catch": None
        if record is None
        else {
            "location_id": record.location_id,
            "location_name": record.location_name,
            "species_name": record.species_name,
            "weight_kg": float(record.weight_kg),
            "caught_on": record.caught_on.isoformat(),
        },
        "locations": {
            "items": [
                {
                    "id": item.id,
                    "name": item.name,
                    "water_type": item.water_type,
                    "image_url": f"/api/v1/locations/{item.id}/image"
                    if item.has_image
                    else None,
                }
                for item in author.locations
            ],
            "page": profile.page,
            "page_size": profile.page_size,
            "total": author.total,
        },
    }


def author_profiles_blueprint(profiles: AuthorProfiles) -> Blueprint:
    blueprint = Blueprint("author_profiles", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @blueprint.get("/authors/<author_id>")
    def get_profile(author_id: str):
        get_active_user()
        profile = profiles.get(
            author_id,
            page_number("page", 1),
            page_number("page_size", DEFAULT_PAGE_SIZE),
        )
        return jsonify(profile_json(profile))

    return blueprint
