import http.server
import json
import threading

import pytest

from app import model_review
from app.store import Problem

P = "/api/v1"


def test_local_review_schema_repair_and_audit(admitted, monkeypatch):
    calls = []
    monkeypatch.setenv("SIGNALFORGE_LOCAL_MODEL", "fixture:local")
    report = admitted.post(P + "/research/TEST-A/run").json()
    evidence = report["claims"][0]["evidence_ids"][0]

    def stub(path, payload, timeout):
        if path == "/api/show":
            return {"details": {"format": "gguf"}, "model_info": {"architecture": "test"}}
        calls.append(payload)
        ids = ["unknown"] if len(calls) == 1 else [evidence]
        return {"message": {"content": json.dumps({"evidence_ids": ids, "assessment": "support"})}}

    monkeypatch.setattr(model_review, "local_request", stub)
    url = f"{P}/research/{report['run_id']}/model-review"
    response = admitted.post(url)
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(calls) == 5 and set(result["roles"]) == {"Judge", "Bull", "Bear", "Forensic"}
    assert all(r["evidence_ids"] == [evidence] for r in result["roles"].values())
    assert admitted.post(url).json() == result and len(calls) == 5
    assert all("tools" not in p for p in calls)
    assert admitted.get(f"{P}/research/{report['run_id']}").json() == report


def test_disabled_or_cloud_provider(admitted, monkeypatch):
    monkeypatch.delenv("SIGNALFORGE_LOCAL_MODEL", raising=False)
    rid = admitted.post(P + "/research/TEST-A/run").json()["run_id"]
    assert admitted.post(f"{P}/research/{rid}/model-review").status_code == 409
    monkeypatch.setattr(model_review, "local_request",
                        lambda *args: {"remote_host": "example.invalid", "details": {"format": "gguf"}})
    with pytest.raises(Problem) as error:
        model_review.review({}, "test")
    assert error.value.status == 503


def test_allegation_links_primary_response(api, dataset):
    _, _, add, _ = dataset
    add("audit.csv", [{"e": "TEST-A", "day": 3, "message": "The auditors found no fraud."}],
        {"entity": "e", "time": "day", "passage": "message"})
    assert api.post(P + "/dataset/ingest").status_code == 200
    result = api.post(P + "/shocks", json={"event_id": "case", "entity_code": "TEST-A",
                                           "passage": "A fraud allegation."}).json()
    assert result["integrity_status"] == "needs_corroboration"
    context = result["related_primary_evidence"]["TEST-A"][0]
    assert context["relation"] == "primary_source_reports_no_fraud"
    doc = api.get(P + "/documents/" + context["evidence_id"]).json()
    assert doc["passage"] == "The auditors found no fraud."


@pytest.fixture
def local_server(monkeypatch):
    """A stand-in model server on a free loopback port. Each test sets the reply it should give."""
    reply = {"status": 200, "body": b"{}"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(reply["status"])
            self.end_headers()
            self.wfile.write(reply["body"])

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(model_review, "LOCAL_SERVER", server.server_address)
    yield reply
    server.shutdown()
    server.server_close()


def test_local_transport_bounds_replies(local_server, monkeypatch):
    local_server["body"] = json.dumps({"ok": True}).encode()
    assert model_review.local_request("/api/show", {"model": "m"}, 3) == {"ok": True}
    local_server["status"] = 500
    with pytest.raises(OSError):
        model_review.local_request("/api/show", {"model": "m"}, 3)
    local_server["status"] = 200
    monkeypatch.setattr(model_review, "MAX_RESPONSE", 1000)
    local_server["body"] = b"[" + b"0," * 1000 + b"0]"
    with pytest.raises(ValueError, match="Oversized"):
        model_review.local_request("/api/chat", {}, 3)


def test_unreachable_model_is_retryable_and_not_recorded(admitted, monkeypatch):
    monkeypatch.setenv("SIGNALFORGE_LOCAL_MODEL", "fixture:local")
    report = admitted.post(P + "/research/TEST-A/run").json()
    calls = []

    def stub(path, payload, timeout):
        if path == "/api/show":
            return {"details": {"format": "gguf"}, "model_info": {"architecture": "test"}}
        calls.append(path)
        raise ConnectionRefusedError

    monkeypatch.setattr(model_review, "local_request", stub)
    url = f"{P}/research/{report['run_id']}/model-review"
    first = admitted.post(url).json()
    assert first["retryable"] is True
    assert all(role["status"] == "unavailable" for role in first["roles"].values())
    # Nothing was recorded, so the next request asks the model again instead of replaying a failure.
    admitted.post(url)
    assert len(calls) == 8
