import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fixtures import write_fixture


@pytest.fixture(autouse=True)
def test_client_host(monkeypatch):
    # The in-process test client names its host "testserver". The desk refuses unknown hosts.
    monkeypatch.setenv("SIGNALFORGE_ALLOWED_HOSTS", "testserver")


@pytest.fixture
def dataset(tmp_path):
    return write_fixture(tmp_path)


@pytest.fixture
def api(tmp_path, dataset):
    app = create_app(tmp_path / "test.sqlite3", dataset[0], key="fixture-key")
    with TestClient(app, headers={"X-Desk-Key": "fixture-key"}) as client:
        yield client


@pytest.fixture
def admitted(api):
    response = api.post("/api/v1/dataset/ingest")
    assert response.status_code == 200, response.text
    return api
