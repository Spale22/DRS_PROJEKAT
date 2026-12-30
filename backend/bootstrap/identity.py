"""Compose registration, credential checking and cookie sessions."""

from datetime import timedelta
from typing import Callable

from flask import Blueprint, Flask
from flask_jwt_extended import JWTManager
from redis import Redis

from backend.api.identity import identity_blueprint
from backend.api.authentication import Authentication, authentication_blueprint
from backend.bootstrap.config import AuthSettings
from backend.infra.persistence.database import Database
from backend.infra.persistence.identity import (
    SqlAlchemyIdentities,
    SqlAlchemyLoginAccounts,
    SqlAlchemyRegistrationUnitOfWork,
)
from backend.infra.redis.login import RedisLoginAttempts
from backend.infra.redis.credentials import RedisCredentialBudget
from backend.infra.redis.sessions import RedisSessionStore
from backend.infra.security.jwt import JwtCookies
from backend.infra.security.passwords import PasswordVerifier, hash_password
from backend.services.identity import RegistrationService
from backend.services.login import LoginService
from backend.services.authentication import (
    ACCESS_SECONDS,
    REFRESH_SECONDS,
    SessionService,
)
from backend.services.realtime import EventPublisher
from backend.api.profile import profile_blueprint
from backend.infra.persistence.profile import SqlAlchemyProfileUnitOfWork
from backend.services.profile import ProfileService
from backend.services.ranking_cache import RankingChange
from backend.api.passwords import password_blueprint
from backend.infra.persistence.passwords import SqlAlchemyPasswordUnitOfWork
from backend.services.passwords import PasswordService
from backend.api.profile_images import profile_image_blueprint
from backend.infra.media.images import process_image_as
from backend.infra.persistence.profile_images import SqlAlchemyProfileImageUnitOfWork
from backend.infra.persistence.user_images import SqlAlchemyUserImages
from backend.services.profile_images import ProfileImage, ProfileImageService
from backend.api.author_requests import author_request_blueprint
from backend.infra.persistence.author_requests import SqlAlchemyAuthorRequestUnitOfWork
from backend.services.author_requests import AuthorRequestService
from backend.api.admin_author_requests import admin_author_request_blueprint
from backend.infra.persistence.admin_author_requests import (
    SqlAlchemyAdminAuthorRequestUnitOfWork,
)
from backend.services.admin_author_requests import AdminAuthorRequestService
from backend.api.admin_users import admin_user_blueprint
from backend.infra.persistence.admin_users import SqlAlchemyAdminUserUnitOfWork
from backend.services.admin_users import AdminUserService


def configure_identity(
    api: Blueprint,
    database: Database,
    redis: Redis,
    allowed_origins: tuple[str, ...],
    trusted_proxy_cidrs: tuple[str, ...] = (),
) -> None:
    credential_budget = RedisCredentialBudget(redis)
    service = RegistrationService(
        lambda: SqlAlchemyRegistrationUnitOfWork(database.sessions),
        hash_password,
        credential_budget,
    )
    api.register_blueprint(
        identity_blueprint(service, allowed_origins, trusted_proxy_cidrs)
    )


def build_login_service(
    database: Database, redis: Redis, *, hmac_secret: bytes
) -> LoginService:
    """Compose credential checking with the shared cluster-wide HMAC key."""
    return LoginService(
        SqlAlchemyLoginAccounts(database.sessions),
        RedisLoginAttempts(redis, hmac_secret),
        PasswordVerifier().verify,
    )


def configure_authentication(
    app: Flask,
    api: Blueprint,
    database: Database,
    redis: Redis,
    settings: AuthSettings,
    allowed_origins: tuple[str, ...],
    publisher: EventPublisher,
    invalidate_ranking: Callable[[RankingChange], bool],
) -> None:
    app.config.update(
        JWT_SECRET_KEY=settings.secret_key,
        JWT_ALGORITHM="HS256",
        JWT_DECODE_ALGORITHMS=["HS256"],
        JWT_TOKEN_LOCATION=["cookies"],
        JWT_COOKIE_SECURE=settings.cookie_secure,
        JWT_COOKIE_SAMESITE="Lax",
        JWT_COOKIE_DOMAIN=None,
        JWT_ACCESS_COOKIE_PATH="/",
        JWT_REFRESH_COOKIE_PATH="/api/v1/auth/",
        JWT_ACCESS_CSRF_COOKIE_PATH="/",
        JWT_REFRESH_CSRF_COOKIE_PATH="/",
        JWT_COOKIE_CSRF_PROTECT=True,
        JWT_CSRF_IN_COOKIES=True,
        JWT_CSRF_CHECK_FORM=False,
        JWT_ACCESS_CSRF_HEADER_NAME="X-CSRF-TOKEN",
        JWT_REFRESH_CSRF_HEADER_NAME="X-CSRF-TOKEN",
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(seconds=ACCESS_SECONDS),
        JWT_REFRESH_TOKEN_EXPIRES=timedelta(seconds=REFRESH_SECONDS),
    )
    JWTManager(app)
    cookies = JwtCookies()
    sessions = SessionService(
        SqlAlchemyIdentities(database.sessions),
        RedisSessionStore(redis),
        cookies,
        publisher,
    )
    authentication = Authentication(sessions, cookies)
    app.extensions["authentication"] = authentication
    app.extensions["ws_auth"] = authentication
    profiles = ProfileService(
        lambda: SqlAlchemyProfileUnitOfWork(database.sessions), invalidate_ranking
    )
    api.register_blueprint(profile_blueprint(profiles, allowed_origins))
    requests = AuthorRequestService(
        lambda: SqlAlchemyAuthorRequestUnitOfWork(database.sessions), publisher
    )
    api.register_blueprint(author_request_blueprint(requests, allowed_origins))
    admin_requests = AdminAuthorRequestService(
        lambda: SqlAlchemyAdminAuthorRequestUnitOfWork(database.sessions),
        app.extensions["job_queue"],
        invalidate_ranking,
    )
    api.register_blueprint(
        admin_author_request_blueprint(admin_requests, allowed_origins)
    )
    admin_users = AdminUserService(
        lambda: SqlAlchemyAdminUserUnitOfWork(database.sessions), invalidate_ranking
    )
    api.register_blueprint(admin_user_blueprint(admin_users, allowed_origins))
    images = ProfileImageService(
        lambda: SqlAlchemyProfileImageUnitOfWork(
            database.sessions,
            lambda session: SqlAlchemyUserImages(session, ProfileImage),
        ),
        lambda content: process_image_as(content, ProfileImage),
        invalidate_ranking,
    )
    api.register_blueprint(profile_image_blueprint(images, allowed_origins))
    passwords = PasswordService(
        lambda: SqlAlchemyPasswordUnitOfWork(database.sessions),
        PasswordVerifier().verify,
        hash_password,
        RedisSessionStore(redis),
        publisher,
        RedisCredentialBudget(redis),
    )
    api.register_blueprint(password_blueprint(passwords, allowed_origins))
    api.register_blueprint(
        authentication_blueprint(
            build_login_service(
                database, redis, hmac_secret=settings.secret_key.encode("utf-8")
            ),
            authentication,
            allowed_origins,
            settings.trusted_proxy_cidrs,
        )
    )
