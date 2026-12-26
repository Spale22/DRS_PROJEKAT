from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.engine import URL

from backend.infra.persistence.database import build_engine


def test_engine_uses_supplied_timeouts(monkeypatch):
    monkeypatch.setenv("DB_POOL_TIMEOUT", "invalid")
    settings = SimpleNamespace(
        pool_timeout=2.5, connect_timeout=3, read_timeout=None, write_timeout=7
    )
    with patch("backend.infra.persistence.database.create_engine") as create_engine:
        build_engine(URL.create("mysql+mysqlconnector"), settings=settings)

    options = create_engine.call_args.kwargs
    assert options["pool_timeout"] == 2.5
    assert options["connect_args"] == {
        "connection_timeout": 3,
        "read_timeout": None,
        "write_timeout": 7,
    }
