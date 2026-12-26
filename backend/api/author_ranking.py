from flask import Blueprint, jsonify

from backend.api.authentication import get_active_user
from backend.services.author_ranking import TOP_AUTHOR_LIMIT, AuthorRanking


def author_ranking_blueprint(ranking: AuthorRanking) -> Blueprint:
    blueprint = Blueprint("author_ranking", __name__)

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/authors/top")
    def top_authors():
        get_active_user()
        items = ranking.top_authors()
        return jsonify(
            items=items, page=1, page_size=TOP_AUTHOR_LIMIT, total=len(items)
        )

    return blueprint
