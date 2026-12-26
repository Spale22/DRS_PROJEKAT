from dataclasses import asdict
from typing import Callable

from flask import Blueprint, Response, jsonify

from backend.api.authentication import get_active_user, require_role
from backend.services.job_queue import JobState
from backend.services.report_pdf import Reports
from backend.services.report_statistics import CatchStatistics, SiteStatistics


def reports_blueprint(
    read_site: Callable[[], SiteStatistics],
    read_catches: Callable[[], CatchStatistics],
    reports: Reports,
) -> Blueprint:
    blueprint = Blueprint("reports", __name__, url_prefix="/admin")

    @blueprint.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    @blueprint.get("/statistics")
    @require_role("admin")
    def statistics():
        site = read_site()
        return jsonify(
            **asdict(site),
            **asdict(read_catches()),
            total_users=site.authors + site.fishers,
        )

    @blueprint.post("/reports")
    @require_role("admin")
    def request_report():
        job_id = reports.request(get_active_user().id)
        return jsonify(id=job_id, status=JobState.QUEUED.value), 202

    @blueprint.get("/reports/<job_id>")
    @require_role("admin")
    def report_status(job_id: str):
        status = reports.status(job_id, get_active_user().id)
        return jsonify(id=job_id, status=status.value)

    @blueprint.get("/reports/<job_id>/download")
    @require_role("admin")
    def download_report(job_id: str):
        pdf = reports.download(job_id, get_active_user().id)
        return Response(
            pdf,
            mimetype="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="izvestaj-o-ribolovu.pdf"'
            },
        )

    return blueprint
