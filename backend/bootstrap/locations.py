"""Compose location use cases with the shared SQL, image, cache and email adapters."""

from flask import Blueprint

from backend.api.locations import locations_blueprint
from backend.infra.media.images import process_image
from backend.infra.persistence.database import Database
from backend.infra.persistence.locations import SqlAlchemyLocationsUnitOfWork
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.services.email_queue import commit_and_enqueue_email
from backend.services.locations import LocationService
from backend.services.mail import EmailKind
from backend.services.ranking_cache import RankingCache


def configure_locations(
    api: Blueprint,
    database: Database,
    cache: RedisCache,
    queue: RqJobQueue,
    generations: RedisRankingGenerations,
) -> LocationService:
    ranking_cache = RankingCache(cache, generations)
    service = LocationService(
        lambda: SqlAlchemyLocationsUnitOfWork(database.sessions),
        process_image=process_image,
        invalidate=ranking_cache.invalidate_after_commit,
        enqueue_comment_email=lambda uow, comment_id: commit_and_enqueue_email(
            uow, queue, EmailKind.LOCATION_COMMENT, comment_id
        ),
        ranking_cache=ranking_cache,
    )
    api.register_blueprint(locations_blueprint(service))
    return service
