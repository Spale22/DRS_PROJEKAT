import pytest

from backend.bootstrap.app import create_app
from backend.bootstrap.config import RedisSettings, Settings, database_url


@pytest.fixture(autouse=True)
def test_jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-jwt-signing-key-at-least-32-bytes")
    monkeypatch.setenv("JWT_COOKIE_SECURE", "false")
    monkeypatch.delenv("AUTH_TRUSTED_PROXY_CIDRS", raising=False)


@pytest.fixture
def test_redis_settings():
    return RedisSettings("redis://localhost:6379/0")


@pytest.fixture
def app_factory(test_redis_settings):
    apps = []

    def make_app(*, settings=None, **options):
        settings = settings or Settings(
            database_url("mysql+mysqlconnector://test@localhost/fishing_test"),
            test_redis_settings,
        )
        app = create_app(settings, **options)
        app.config["TESTING"] = True
        apps.append(app)
        return app

    yield make_app

    for app in apps:
        app.extensions["redis"].close()
        app.extensions["database"].engine.dispose()
