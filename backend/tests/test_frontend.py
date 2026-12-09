import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from serve import check_key, demo_app


def test_launcher_refuses_guessable_keys():
    for weak in ("", "   ", "short-key", "fifteen-chars!!"):
        with pytest.raises(SystemExit):
            check_key(weak)
    assert check_key("  sixteen-chars-ok  ") == "sixteen-chars-ok"


def test_frontend_starts_without_private_data(tmp_path):
    with TestClient(create_app(tmp_path / "test.db", tmp_path, key="fixture")) as client:
        page = client.get("/")
        assert page.status_code == 200 and "SignalForge" in page.text
        policy = page.headers["content-security-policy"]
        assert "connect-src 'self'" in policy and "font-src 'self'" in policy
        for path in ("desk.css", "views.js", "desk.js", "mark.svg", "fonts/InstrumentSerif-Regular.woff2",
                     "fonts/InstrumentSerif-Italic.woff2", "fonts/IBMPlexMono-Regular.ttf", "fonts/IBMPlexMono-Medium.ttf"):
            assert client.get("/desk-assets/" + path).status_code == 200
        assert client.get("/desk-sample.json").json()["dataset"] == "synthetic-tests-only"
        assert client.get("/api/v1/research?entity_code=TEST-A").status_code == 401
        assert client.get("/api/v1/shocks").status_code == 401
        client.headers["X-Desk-Key"] = "fixture"
        assert client.get("/api/v1/research?entity_code=TEST-A").json() is None
        assert client.get("/api/v1/shocks").json() == {"shocks": [], "total": 0}


def test_desk_reopens_recorded_research_and_shocks(tmp_path):
    with TestClient(demo_app(tmp_path, "fixture"), headers={"X-Desk-Key": "fixture"}) as client:
        p = "/api/v1/"
        latest = client.get(p + "research?entity_code=TEST-A").json()
        assert latest["entity_code"] == "TEST-A"
        assert client.get(p + "research?entity_code=TEST-A&view=historical").json() is None
        event = client.post(p + "shocks", json={"event_id": "rate-release", "entity_code": "TEST-A",
                            "passage": "Borrowing costs rose.", "reference_id": "fixture-event"}).json()
        index = client.get(p + "shocks").json()
        assert index["total"] == 1 and index["shocks"][0]["shock_id"] == event["shock_id"]
        assert index["shocks"][0]["affected_entities"] == ["TEST-A", "TEST-B"]
        assert client.get(p + "research?entity_code=TEST-A").json()["run_id"] == event["changes"]["TEST-A"]["after"]["run_id"]
        history = client.get(p + "forecasts?entity_code=TEST-A&view=live").json()
        assert [f["probability"] for f in history["forecasts"]] == [0.57, 0.68]
        assert history["total"] == 2
