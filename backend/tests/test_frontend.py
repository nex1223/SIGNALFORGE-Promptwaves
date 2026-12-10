import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from demo import walkthrough
from serve import check_key, demo_app

ROOT = Path(__file__).resolve().parents[2]
SAVED = ROOT / "examples" / "synthetic-walkthrough.json"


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
        for path in ("desk.css", "noscript.css", "views.js", "signal.js", "desk.js", "mark.svg",
                     "fonts/InstrumentSerif-Regular.woff2",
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


def test_saved_walkthrough_matches_the_engine():
    # The desk shows the saved walkthrough before anyone connects, so its figures must be ones the
    # engine produces. Only identifiers and timestamps may differ between runs.
    saved, fresh = json.loads(SAVED.read_text(encoding="utf-8")), walkthrough()
    stable = ("probability", "direction", "target", "model_version", "prompt_version")
    for field in ("dataset", "cutoff", "research", "citation", "paper_portfolio", "disclosure"):
        assert saved[field] == fresh[field], field
    assert {k: saved["forecast"][k] for k in stable} == {k: fresh["forecast"][k] for k in stable}
    assert [{k: v for k, v in s.items() if k != "audit_id"} for s in saved["shocks"]] == \
           [{k: v for k, v in s.items() if k != "audit_id"} for s in fresh["shocks"]]
    assert [(s["status"], s["before_probability"], s["after_probability"]) for s in saved["shocks"]] == [
        ("admissible", 0.68, 0.57), ("needs_corroboration", 0.57, 0.57), ("quarantined", 0.57, 0.57)]


class InlineCode(HTMLParser):
    """Collects anything in the page that a strict CSP would block: inline code, styles and handlers."""
    def __init__(self):
        super().__init__()
        self.found, self.open_script = [], False

    def handle_starttag(self, tag, attrs):
        names = {name for name, _ in attrs}
        if tag == "style" or "style" in names or any(name.startswith("on") for name in names):
            self.found.append(tag)
        if tag == "script" and "src" not in names:
            self.found.append("inline script")
        self.open_script = tag == "script"

    def handle_data(self, data):
        if self.open_script and data.strip():
            self.found.append("script body")


def test_page_needs_no_inline_code():
    # The policy has no 'unsafe-inline', so the page and the markup its scripts build must not rely on it.
    parser = InlineCode()
    parser.feed((ROOT / "frontend" / "index.html").read_text(encoding="utf-8"))
    assert parser.found == []
    for script in ("desk.js", "views.js", "signal.js"):
        source = (ROOT / "frontend" / script).read_text(encoding="utf-8")
        assert not re.search(r"""\sstyle=["']|\son[a-z]+=["']|javascript:|eval\(|new Function""", source), script
        assert "http://" not in source and "https://" not in source, script
