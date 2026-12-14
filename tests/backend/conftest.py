import pytest

from backend.bootstrap.app import create_app
from backend.bootstrap.config import Settings, database_url


@pytest.fixture
def app_factory():
    apps = []

    def make_app(*, settings=None, **options):
        settings = settings or Settings(
            database_url("mysql+mysqlconnector://test@localhost/fishing_test")
        )
        app = create_app(settings, **options)
        app.config["TESTING"] = True
        apps.append(app)
        return app

    yield make_app

    for app in apps:
        app.extensions["database"].engine.dispose()
