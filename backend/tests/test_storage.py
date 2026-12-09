import hashlib

from fastapi.testclient import TestClient

from app.main import create_app
from app.store import transaction

P = "/api/v1"


def test_reopen_preserves_forecast_and_detects_changed_source(admitted, dataset, tmp_path):
    old = admitted.post(P + "/research/TEST-A/run").json()
    folder = dataset[0]
    (folder / "filings.csv").write_text("changed after admission")
    path = tmp_path / "test.sqlite3"
    with TestClient(create_app(path, folder, key="fixture-key"), headers={"X-Desk-Key": "fixture-key"}) as reopened:
        failed = reopened.post(P + "/dataset/ingest")
        assert failed.status_code == 422
        audit = reopened.get(P + "/audit/" + failed.json()["audit_id"]).json()
        assert audit["action"] == "dataset.rejected" and "checksum" in audit["detail"]
        assert reopened.get(P + "/research/" + old["run_id"]).json() == old
        assert reopened.get(P + "/forecasts").json()["total"] == 1
    with transaction(path) as db:
        pending = db.execute("SELECT id FROM documents WHERE origin='reference' LIMIT 1").fetchone()[0]
    assert admitted.get(P + "/documents/" + pending).status_code == 404


def test_missing_calendar_blocks_stress(api, dataset):
    _, _, add, _ = dataset
    add("earlier.csv", [{"e": "TEST-A", "t": 0, "v": 99}],
        {"entity": "e", "time": "t", "close": "v"})
    assert api.post(P + "/dataset/ingest").status_code == 200
    for entity in ["TEST-A", "TEST-B"]:
        api.post(f"{P}/research/{entity}/run").raise_for_status()
    result = api.post(P + "/portfolio/rebalance").json()
    assert result["rejected_constraints"] == ["stress_history_unavailable"]
    assert result["cash"] == 1 and result["proposed_stress"]["max_drawdown"] is None


def test_source_types_share_retrieval_budget(api, dataset):
    _, _, add, _ = dataset
    add("dense.csv", [{"e": "TEST-A", "t": 3, "v": 104, "id": i} for i in range(125)],
        {"entity": "e", "time": "t", "close": "v", "source_id": "id"}, source_type="price")
    api.post(P + "/dataset/ingest").raise_for_status()
    result = api.post(P + "/research/TEST-A/run").json()
    assert len(result["analyzed_evidence_ids"]) == 96
    assert any(c["claim"] == "Revenue rose." and c["support_status"] == "supported" for c in result["claims"])


def test_blank_jsonl_lines_are_skipped(dataset, tmp_path):
    folder, manifest, _, save = dataset
    prices = folder / "prices.jsonl"
    prices.write_text(prices.read_text().replace("\n", "\n\n", 1) + "\n")  # a gap and a trailing blank line
    spec = next(f for f in manifest["files"] if f["file"] == "prices.jsonl")
    spec["sha256"] = hashlib.sha256(prices.read_bytes()).hexdigest()
    save()
    with TestClient(create_app(tmp_path / "blank.sqlite3", folder, key="fixture-key"),
                    headers={"X-Desk-Key": "fixture-key"}) as client:
        admitted = client.post(P + "/dataset/ingest")
        assert admitted.status_code == 200, admitted.text
        stats = next(f for f in admitted.json()["files"] if f["file"] == "prices.jsonl")
        assert stats["rows"] == 6 and stats["stored"] == 6
