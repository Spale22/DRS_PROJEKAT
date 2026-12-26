from __future__ import annotations

from typing import TYPE_CHECKING

from backend.domain.users import UserRole
from backend.infra.persistence.author_ranking import SqlAlchemyAuthorRankings
from backend.infra.persistence.catch_queries import SqlAlchemyCatchQueries
from backend.infra.persistence.identity import SqlAlchemyIdentities
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.infra.reports.pdf import render_report_pdf
from backend.services.author_ranking import AuthorRanking
from backend.services.ranking_cache import RankingCache
from backend.services.report_pdf import REPORT_JOB_KIND, ReportPdfStore
from backend.services.report_statistics import read_catch_statistics

if TYPE_CHECKING:
    from backend.bootstrap.jobs import JobResources


def run_report_job(resources: JobResources, kind: str, requester_id: str) -> None:
    if kind != REPORT_JOB_KIND or not isinstance(requester_id, str):
        raise ValueError("Invalid report job arguments.")
    sessions = resources.database.sessions
    requester = SqlAlchemyIdentities(sessions).by_id(requester_id)
    if requester is None or requester.role != UserRole.ADMIN.value:
        raise PermissionError(
            "The report requester no longer has administrator access."
        )

    ranking = AuthorRanking(
        SqlAlchemyAuthorRankings(sessions).top,
        RankingCache(
            resources.cache,
            RedisRankingGenerations(resources.redis),
            resources.settings.ranking_ttl_seconds,
        ),
    )
    catches = read_catch_statistics(SqlAlchemyCatchQueries(sessions))
    species = catches.most_common_species
    pdf = render_report_pdf(
        authors=ranking.report_authors(),
        total_catches=catches.total_catches,
        most_common_species=species.species_name if species is not None else None,
        font_path=resources.settings.report_font_path,
    )
    store = ReportPdfStore(resources.cache, resources.result_ttl)
    store.save(resources.job_id, pdf)
