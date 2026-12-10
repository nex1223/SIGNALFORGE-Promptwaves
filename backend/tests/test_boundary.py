"""The desk's HTTP boundary: host names, keys, headers and request bounds."""
import pytest
from fastapi.testclient import TestClient

from app.main import MAX_OFFSET, create_app, host_name

P = "/api/v1"


def test_host_names_are_parsed_strictly():
    assert host_name("127.0.0.1:8000") == "127.0.0.1"
    assert host_name("LOCALHOST") == "localhost"
    assert host_name("[::1]:8000") == "::1"
    for malformed in ("", "127.0.0.1:port", "evil.example:80:80", "[::1", "user@localhost", "local host"):
        assert host_name(malformed) is None, malformed


def test_unknown_hosts_are_refused(tmp_path, monkeypatch):
    # DNS rebinding: a page on another site points its own name at 127.0.0.1. Its requests still
    # carry that name in the Host header, so the desk refuses them before reading anything else.
    monkeypatch.delenv("SIGNALFORGE_ALLOWED_HOSTS")
    app = create_app(tmp_path / "hosts.db", tmp_path, key="fixture-key")
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"X-Desk-Key": "fixture-key"}) as client:
        assert client.get("/").status_code == 200
        for name in ("localhost:8000", "[::1]:8000"):
            assert client.get(P + "/dataset/status", headers={"host": name}).status_code == 200
        refused = client.get(P + "/dataset/status", headers={"host": "rebound.example"})
        assert refused.status_code == 400 and refused.json()["request_id"] == refused.headers["x-request-id"]
        assert refused.headers["x-frame-options"] == "DENY"
        assert client.get("/", headers={"host": "testserver"}).status_code == 400
        assert client.get("/", headers={"host": "127.0.0.1:x"}).status_code == 400
    # A configured name, such as a demo tunnel's, is served alongside the loopback names.
    monkeypatch.setenv("SIGNALFORGE_ALLOWED_HOSTS", " Desk.Example , [::2] ")
    with TestClient(create_app(tmp_path / "tunnel.db", tmp_path, key="fixture-key"),
                    base_url="http://desk.example") as client:
        assert client.get(P + "/health").status_code == 200
        for name in ("localhost", "[::2]:443"):
            assert client.get(P + "/health", headers={"host": name}).status_code == 200
        assert client.get(P + "/health", headers={"host": "other.example"}).status_code == 400


def test_keyless_requests_never_pause_the_desk(tmp_path):
    # Other sites can make a browser send requests without a key (a no-cors fetch, a CORS
    # preflight) but never with one. If those counted as failed guesses, any page could lock the
    # operator out.
    app = create_app(tmp_path / "keyless.db", tmp_path, key="fixture-key", failed_keys_per_minute=3)
    with TestClient(app) as client:
        for _ in range(10):
            assert client.get(P + "/forecasts").status_code == 401
            assert client.options(P + "/forecasts", headers={"Origin": "https://elsewhere.example",
                                  "Access-Control-Request-Headers": "x-desk-key"}).status_code == 401
        assert client.get(P + "/forecasts", headers={"X-Desk-Key": "fixture-key"}).status_code == 200
        # Presented keys still count: a repeated header is a failed attempt, not a bypass.
        assert client.get(P + "/forecasts", headers=[("X-Desk-Key", "fixture-key"),
                                                      ("X-Desk-Key", "fixture-key")]).status_code == 401
        assert client.get(P + "/forecasts", headers={"X-Desk-Key": "fixture-ke"}).status_code == 401
        assert client.get(P + "/forecasts", headers={"X-Desk-Key": "fixture-key-and-more"}).status_code == 401
        assert client.get(P + "/forecasts", headers={"X-Desk-Key": "fixture-key"}).status_code == 429
        # No CORS grant is ever made, so a browser on another site cannot read a response.
        assert "access-control-allow-origin" not in client.get(P + "/health").headers


def test_every_response_carries_the_security_headers(tmp_path):
    app = create_app(tmp_path / "headers.db", tmp_path, key="fixture-key")
    with TestClient(app) as client:
        responses = {path: client.get(path) for path in
                     ("/", "/docs", "/openapi.json", P + "/health", P + "/forecasts", "/desk-assets/desk.js",
                      "/desk-assets/index.html", "/missing")}
        responses["POST /"] = client.post("/")
        for path, response in responses.items():
            headers = response.headers
            assert headers["x-content-type-options"] == "nosniff", path
            assert headers["cross-origin-opener-policy"] == "same-origin", path
            assert headers["cross-origin-resource-policy"] == "same-origin", path
            assert headers["cache-control"] == "no-store" and headers["referrer-policy"] == "no-referrer", path
            assert len(headers.get_list("content-security-policy")) == 1, path
            assert "frame-ancestors 'none'" in headers["content-security-policy"], path
            assert "server" not in headers or "uvicorn" not in headers["server"], path
        assert "script-src 'self'" in responses["/"].headers["content-security-policy"]
        # The page's own file under /desk-assets/ cannot be used to run the desk outside its policy.
        assert responses["/desk-assets/index.html"].headers["content-security-policy"].startswith("default-src 'none'")


@pytest.mark.parametrize("path", ["forecasts", "shocks"])
def test_pagination_offsets_are_bounded(admitted, path):
    # An offset past SQLite's integer range once surfaced as a 500.
    assert admitted.get(f"{P}/{path}", params={"offset": 10**20}).status_code == 422
    assert admitted.get(f"{P}/{path}", params={"offset": -1}).status_code == 422
    page = admitted.get(f"{P}/{path}", params={"offset": MAX_OFFSET})
    assert page.status_code == 200 and page.json()[path] == []


@pytest.mark.parametrize("field", ["event_id", "entity_code", "reference_id"])
@pytest.mark.parametrize("hidden", ["\u202e", "\u200b", "\n", "\x00", "\x7f"])
def test_identifiers_refuse_hidden_characters(admitted, field, hidden):
    item = {"event_id": "event", "entity_code": "TEST-A", "passage": "Revenue rose.", "reference_id": "ref"}
    item[field] = item[field][:2] + hidden + item[field][2:]
    response = admitted.post(P + "/shocks", json=item)
    assert response.status_code == 422 and "request_id" in response.json()


def test_hidden_characters_in_a_passage_are_quarantined(admitted):
    # Passages keep invisible characters so that the integrity gate can see and quarantine them.
    item = {"event_id": "zero-width", "entity_code": "TEST-A", "passage": "Revenue\u200b rose."}
    shock = admitted.post(P + "/shocks", json=item).json()
    assert shock["integrity_status"] == "quarantined"
    assert shock["changes"]["TEST-A"]["probability_delta"] in (0, None)


def test_lone_surrogates_are_refused(admitted):
    body = b'{"event_id":"s","entity_code":"TEST-A","passage":"Revenue rose \\ud800."}'
    response = admitted.post(P + "/shocks", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422


def test_shock_latency_is_measured(admitted):
    shock = admitted.post(P + "/shocks", json={"event_id": "timed", "entity_code": "TEST-A",
                                               "passage": "Borrowing costs rose.", "reference_id": "fixture-event"})
    assert shock.json()["latency_ms"] > 0


def test_chunked_bodies_are_bounded_without_a_declared_length(admitted):
    # A chunked upload declares no Content-Length, so the limit is enforced while reading.
    chunks = (b"x" * 16384 for _ in range(5))
    response = admitted.post(P + "/shocks", content=chunks, headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    # Arabic-Indic digits pass str.isdecimal(), so the check must also insist on ASCII.
    for declared in (b"70000", b"1e9", b"-1", "\u0661\u0662".encode()):
        refused = admitted.post(P + "/dataset/ingest", content=b"", headers={"Content-Length": declared})
        assert refused.status_code in (400, 413), declared


def test_storage_failures_answer_503_without_detail(tmp_path):
    database = tmp_path / "gone.sqlite3"
    app = create_app(database, tmp_path, key="fixture-key")
    with TestClient(app, headers={"X-Desk-Key": "fixture-key"}) as client:
        assert client.get(P + "/health").status_code == 200
        database.unlink()
        database.mkdir()  # The ledger path now names a folder, which SQLite cannot open.
        response = client.get(P + "/dataset/status")
        assert response.status_code == 503 and response.json()["error"] == "Storage is unavailable. Retry later."
        assert str(tmp_path) not in response.text
