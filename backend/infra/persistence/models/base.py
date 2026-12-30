"""Dependency-free declarative base for SQLAlchemy model registration."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
