"""Attach registration to the existing API and persistence foundations."""

from flask import Blueprint
from redis import Redis

from backend.api.identity import identity_blueprint
from backend.infra.persistence.database import Database
from backend.infra.persistence.identity import SqlAlchemyLoginAccounts, SqlAlchemyRegistrationUnitOfWork
from backend.infra.redis.login import RedisLoginAttempts
from backend.infra.security.passwords import PasswordVerifier, hash_password
from backend.services.identity import RegistrationService
from backend.services.login import LoginService


def configure_identity(api: Blueprint, database: Database, allowed_origins: tuple[str, ...]) -> None:
    service = RegistrationService(
        lambda: SqlAlchemyRegistrationUnitOfWork(database.sessions), hash_password
    )
    api.register_blueprint(identity_blueprint(service, allowed_origins))


def build_login_service(database: Database, redis: Redis, *, hmac_secret: bytes) -> LoginService:
    """Compose credential checking; the cookie/session endpoint is added later."""
    return LoginService(
        SqlAlchemyLoginAccounts(database.sessions), RedisLoginAttempts(redis, hmac_secret),
        PasswordVerifier().verify,
    )
