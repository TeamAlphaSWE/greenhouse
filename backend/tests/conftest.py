import mongomock
import pytest

from app import create_app


@pytest.fixture
def app():
    return create_app({
        "TESTING": True,
        "MONGO_CLIENT": mongomock.MongoClient(),
        "MONGO_DB_NAME": "greenhouse_test",
        "GATEWAY_API_TOKEN": "test-gateway-token",
        "AI_BASE_URL": None,
        "AI_API_KEY": None,
        "AI_MODEL": None,
    })


@pytest.fixture
def client(app):
    return app.test_client()
