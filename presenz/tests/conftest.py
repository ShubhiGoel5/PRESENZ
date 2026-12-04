import os
import tempfile

os.environ["PRESENZ_DATA_DIR"] = tempfile.mkdtemp()

import pytest
from fastapi.testclient import TestClient


def reset_db():
    from backend.database import db
    from backend.seed import seed
    for name in db.COLLECTIONS:
        db[name].delete_many({})
    seed()


@pytest.fixture(scope="session")
def client():
    from backend.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def fresh(client):
    """Function-scoped clean database with the demo seed."""
    reset_db()
    return client
