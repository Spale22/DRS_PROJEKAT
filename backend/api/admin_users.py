"""Admin-only user list and explicit-mode deletion; persistence stays in Infra."""

from flask import Blueprint, abort, jsonify, request

from backend.api.authentication import get_active_user, require_role
from backend.api.pagination import account_pagination
from backend.api.timestamps import utc_timestamp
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
        page, page_size = account_pagination("role")
        result = service.list(
            get_active_user(), request.args.get("role", "all"), page, page_size
        )
        return jsonify(
            items=[
                dict(
                    id=item.id,
                    first_name=item.first_name,
                    last_name=item.last_name,
                    email=item.email,
                    role=item.role,
                    created_at=utc_timestamp(item.created_at, timespec="auto"),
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
