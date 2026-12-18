"""Attach registration to the existing API and persistence foundations."""

from flask import Blueprint

from backend.api.identity import identity_blueprint
from backend.infra.persistence.database import Database
from backend.infra.persistence.identity import SqlAlchemyRegistrationUnitOfWork
from backend.infra.security.passwords import hash_password
from backend.services.identity import RegistrationService


def configure_identity(api: Blueprint, database: Database, allowed_origins: tuple[str, ...]) -> None:
    service = RegistrationService(
        lambda: SqlAlchemyRegistrationUnitOfWork(database.sessions), hash_password
    )
    api.register_blueprint(identity_blueprint(service, allowed_origins))
