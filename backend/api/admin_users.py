"""Admin-only user list and explicit-mode deletion; persistence stays in Infra."""

from datetime import timezone
import re

from flask import Blueprint, abort, jsonify, request

from backend.api.authentication import get_active_user, require_role
from backend.services.errors import ValidationError


def admin_user_blueprint(service, allowed_origins):
    blueprint = Blueprint("admin_users", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/admin/users")
    @require_role("admin")
    def list_users():
        if set(request.args) - {"page", "page_size", "role"} or any(
            len(request.args.getlist(key)) != 1 for key in request.args
        ):
            raise ValidationError("Parametri liste nisu ispravni.")
        values = [request.args.get("page", "1"), request.args.get("page_size", "20")]
        if any(re.fullmatch(r"[1-9][0-9]{0,6}", value) is None for value in values):
            raise ValidationError("Paginacija nije ispravna.")
        result = service.list(
            get_active_user(), request.args.get("role", "all"), *map(int, values)
        )
        return jsonify(
            items=[
                dict(
                    id=item.id,
                    first_name=item.first_name,
                    last_name=item.last_name,
                    email=item.email,
                    role=item.role,
                    created_at=item.created_at.replace(tzinfo=timezone.utc)
                    .isoformat()
                    .replace("+00:00", "Z"),
                )
                for item in result.items
            ],
            page=result.page,
            page_size=result.page_size,
            total=result.total,
        )

    @blueprint.delete("/admin/users/<user_id>")
    @require_role("admin")
    def delete_user(user_id):
        if request.headers.get("Origin") not in allowed_origins:
            abort(403)
        if (
            set(request.args) != {"mode"}
            or len(request.args.getlist("mode")) != 1
            or request.content_length
            or request.get_data()
        ):
            raise ValidationError(
                "Brisanje zahteva jedan eksplicitan mode parametar i prazno telo."
            )
        result = service.delete(get_active_user(), user_id, request.args["mode"])
        return jsonify(id=result.id, mode=result.mode)

    return blueprint
