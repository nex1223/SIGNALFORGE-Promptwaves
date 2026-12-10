"""Malformed official files are refused whole: nothing is stored, and no raw value is echoed back."""
import hashlib
import json
import os

import pytest

from app.store import transaction

P = "/api/v1"
TEXT = {"entity": "e", "time": "t", "passage": "v"}

# Each case adds one bad file to the otherwise valid synthetic dataset.
CASES = {
    "fractional ordinal": ("bad.csv", b"e,t,v\nX,1.5,Revenue rose.\n", TEXT),
    "repeated JSON field": ("bad.jsonl", b'{"e":"X","e":"Y","t":1,"v":"a"}\n', TEXT),
    "repeated CSV column": ("bad.csv", b"e,e,t,v\nX,Y,1,a\n", TEXT),
    "unnamed CSV column": ("bad.csv", b"e,,t,v\nX,Y,1,a\n", TEXT),
    "extra CSV field": ("bad.csv", b"e,t,v\nX,1,a,SECRET-EXTRA\n", TEXT),
    "short CSV record": ("bad.csv", b"e,t,v\nX,1\n", TEXT),
    "JSON line not an object": ("bad.jsonl", b"[1, 2]\n", TEXT),
    "boolean entity": ("bad.jsonl", b'{"e":true,"t":1,"v":"a"}\n', TEXT),
    "control character in entity": ("bad.csv", b'e,t,v\n"X\x01SECRET",1,a\n', TEXT),
    "inconsistent JSON columns": ("bad.jsonl", b'{"e":"X","t":1,"v":"a"}\n{"e":"X","t":1,"v":"b","w":1}\n', TEXT),
    "boolean close": ("bad.jsonl", b'{"e":"X","t":1,"p":true}\n', {"entity": "e", "time": "t", "close": "p"}),
    "infinite close": ("bad.csv", b"e,t,p\nX,1,1e999\n", {"entity": "e", "time": "t", "close": "p"}),
    "blank passage": ("bad.csv", b'e,t,v\nX,1,"   "\n', TEXT),
    "numeric passage": ("bad.jsonl", b'{"e":"X","t":1,"v":12}\n', TEXT),
    "header only": ("bad.csv", b"e,t,v\n", TEXT),
    "not UTF-8": ("bad.csv", b"e,t,v\nX,1,caf\xe9 SECRET\n", TEXT),
    "lone surrogate": ("bad.jsonl", b'{"e":"X","t":1,"v":"\\ud800 SECRET"}\n', TEXT),
    "unmapped column": ("bad.csv", b"e,t,v\nX,1,a\n", {"entity": "e", "time": "missing", "passage": "v"}),
    "oversized passage": ("bad.csv", b"e,t,v\nX,1," + b"a" * 12001 + b"\n", TEXT),
}


def add_raw(dataset, name, payload, columns):
    root, manifest, _, save = dataset
    (root / name).write_bytes(payload)
    manifest["files"].append({"file": name, "sha256": hashlib.sha256(payload).hexdigest(), "admission": "primary",
                              "source_type": "fixture", "columns": columns})
    save()


def assert_nothing_stored(api, tmp_path):
    assert api.get(P + "/dataset/status").json()["status"] == "awaiting_dataset"
    with transaction(tmp_path / "test.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 0


@pytest.mark.parametrize("case", CASES)
def test_malformed_files_are_refused_whole(api, dataset, tmp_path, case):
    name, payload, columns = CASES[case]
    add_raw(dataset, name, payload, columns)
    response = api.post(P + "/dataset/ingest")
    assert response.status_code == 422, response.text
    problem = response.json()
    assert problem["error"].startswith(f"Dataset import failed at {name}") and problem["audit_id"]
    assert "SECRET" not in response.text
    assert_nothing_stored(api, tmp_path)


def test_manifest_with_a_repeated_key_is_refused(api, dataset, tmp_path):
    root, manifest, _, _ = dataset
    text = json.dumps(manifest)
    (root / "manifest.json").write_text(text[:-1] + ', "cutoff": 99}')
    assert api.post(P + "/dataset/ingest").status_code == 422
    assert_nothing_stored(api, tmp_path)


def test_dataset_with_only_future_records_is_refused(api, dataset, tmp_path):
    _, manifest, _, save = dataset
    manifest["cutoff"] = 0
    save()
    response = api.post(P + "/dataset/ingest")
    assert response.status_code == 422 and "no historical records" in response.json()["error"]
    assert_nothing_stored(api, tmp_path)


def test_a_ledger_keeps_its_first_dataset(admitted, dataset):
    _, manifest, _, save = dataset
    manifest["dataset_id"] = "a-different-dataset"
    save()
    response = admitted.post(P + "/dataset/ingest")
    assert response.status_code == 409 and "different dataset manifest" in response.json()["error"]


def test_linked_source_files_are_refused(api, dataset, tmp_path):
    root, manifest, _, save = dataset
    outside = tmp_path / "outside.csv"
    outside.write_bytes(b"e,t,v\nX,1,Revenue rose.\n")
    try:
        os.symlink(outside, root / "linked.csv")
    except OSError:
        pytest.skip("Creating symbolic links needs extra privileges on this system.")
    manifest["files"].append({"file": "linked.csv", "sha256": hashlib.sha256(outside.read_bytes()).hexdigest(),
                              "admission": "primary", "source_type": "fixture", "columns": TEXT})
    save()
    assert api.post(P + "/dataset/ingest").status_code == 422
    assert_nothing_stored(api, tmp_path)
