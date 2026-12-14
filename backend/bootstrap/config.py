import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


def database_url(value: Optional[str] = None) -> URL:
    if value is None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        value = os.environ.get("DATABASE_URL", "")
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValueError("Set DATABASE_URL to a valid MySQL Connector URL.") from None
    if url.drivername != "mysql+mysqlconnector" or not url.database:
        raise ValueError("DATABASE_URL must use mysql+mysqlconnector and name a database.")
    return url


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    log_level: int = logging.INFO

    @classmethod
    def from_env(cls) -> "Settings":
        url = database_url()
        level = os.environ.get("LOG_LEVEL", "INFO").upper()
        log_level = getattr(logging, level, None)
        if not isinstance(log_level, int):
            raise ValueError("Set LOG_LEVEL to a valid logging level.")
        return cls(database_url=url, log_level=log_level)
