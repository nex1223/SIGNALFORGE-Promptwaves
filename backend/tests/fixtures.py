"""Artificial regression inputs only. Never mount these as competition data."""
import csv
import hashlib
import json


def write_fixture(tmp_path):
    root = tmp_path / "synthetic"
    root.mkdir()
    target = {"kind": "positive_return", "definition": "Fixture-only binary event",
              "benchmark": "Fixture reference", "horizon": "fixture interval", "source_locator": "test rule 1"}
    manifest = {"schema_version": 1, "dataset_id": "synthetic-tests-only", "clock": "ordinal", "cutoff": 3,
                "cutoff_source": "test rule 1", "target": target, "files": []}

    def add(name, rows, columns, admission="primary", source_type="fixture"):
        path = root / name
        if name.endswith(".csv"):
            with path.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        else:
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        spec = {"file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "admission": admission, "source_type": source_type, "columns": columns}
        manifest["files"].append(spec)
        save()

    def save():
        (root / "manifest.json").write_text(json.dumps(manifest))

    fields = {"entity": "code", "time": "day", "passage": "text", "available": "released"}
    add("filings.csv", [
        {"code": "TEST-A", "day": 2, "released": 2, "text": "Revenue rose."},
        {"code": "TEST-A", "day": 2, "released": 2, "text": "Revenue rose."},
        {"code": "TEST-A", "day": 1, "released": 5, "text": "Unavailable statement."},
        {"code": "TEST-A", "day": 6, "released": 6, "text": "Future statement."},
        {"code": "TEST-B", "day": 2, "released": 2, "text": "Revenue grew."}], fields)
    add("prices.jsonl", [{"code": e, "day": d, "close": price, "sector": "Test sector"}
                         for e in ["TEST-A", "TEST-B"] for d, price in [(1, 100), (2, 102), (3, 104)]],
        {"entity": "code", "time": "day", "close": "close", "sector": "sector"}, source_type="price")
    add("judge.csv", [{"code": e, "day": 4, "event": "fixture-event", "text": "Borrowing costs rose."}
                      for e in ["TEST-A", "TEST-B"]],
        {"entity": "code", "time": "day", "passage": "text", "source_id": "event"}, "judge_reference")
    return root, manifest, add, save
