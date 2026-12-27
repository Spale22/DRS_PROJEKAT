import subprocess
import sys
from unittest.mock import call, patch

import pytest

from backend.bootstrap.engine import initialize_demo, main


def test_demo_initializes_in_order_only_when_enabled(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("DEMO_SEED_ENABLED", raising=False)
    with patch("backend.bootstrap.engine.subprocess.run") as run:
        initialize_demo()
        run.assert_not_called()
        monkeypatch.setenv("DEMO_SEED_ENABLED", "false")
        initialize_demo()
        run.assert_not_called()
        monkeypatch.setenv("DEMO_SEED_ENABLED", "true")
        initialize_demo()
        assert run.call_args_list == [
            call(
                [
                    sys.executable,
                    "-m",
                    "alembic",
                    "-c",
                    "db/alembic.ini",
                    "upgrade",
                    "head",
                ],
                check=True,
            ),
            call([sys.executable, "-m", "db.seed"], check=True),
        ]


@pytest.mark.parametrize("environment", ["production", "staging", ""])
def test_demo_rejected_before_migration(monkeypatch, environment):
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("DEMO_SEED_ENABLED", "true")
    with patch("backend.bootstrap.engine.subprocess.run") as run:
        with pytest.raises(ValueError, match="APP_ENV"):
            initialize_demo()
        run.assert_not_called()


def test_failed_migration_stops_engine_before_seeding(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DEMO_SEED_ENABLED", "true")
    monkeypatch.setenv("ENGINE_APP", "app")
    monkeypatch.setenv("WORKER_MODULE", "worker")
    with (
        patch("backend.bootstrap.engine.subprocess.run") as run,
        patch("backend.bootstrap.engine.subprocess.Popen") as start,
    ):
        run.side_effect = subprocess.CalledProcessError(1, "alembic")
        assert main() == 1
        run.assert_called_once()
        start.assert_not_called()
