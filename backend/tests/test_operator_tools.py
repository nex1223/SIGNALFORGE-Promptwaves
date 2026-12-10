"""Command-line tools the operator runs on their own machine: the launcher, the scorer and the file inspector."""
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

import serve
from app import inspect_files, scoring

P = "/api/v1"


def test_launcher_options():
    defaults = serve.options([])
    assert (defaults.port, defaults.demo) == (8000, False)
    chosen = serve.options(["--demo", "--port", "8123"])
    assert (chosen.port, chosen.demo) == (8123, True)
    for bad in ("0", "65536", "-1", "80.5", "port", "\uff18\uff10", "123456"):
        with pytest.raises(SystemExit):
            serve.options(["--port", bad])


def test_launcher_refuses_keys_a_browser_cannot_send():
    cyrillic = "\u043a\u043b\u044e\u0447-" * 4  # sixteen Cyrillic letters and hyphens
    for unsendable in ("sixteen chars ok!", cyrillic, "tab\tinside-sixteen"):
        with pytest.raises(SystemExit):
            serve.check_key(unsendable)


def test_launcher_listens_on_loopback_without_a_server_banner(monkeypatch):
    calls = []
    monkeypatch.setattr(serve.uvicorn, "run", lambda app, **kwargs: calls.append(kwargs))
    serve.serve(object(), 8123)
    assert calls == [{"host": "127.0.0.1", "port": 8123, "access_log": False, "server_header": False}]


def test_scoring_cli_resolves_a_released_outcome(admitted, tmp_path, capsys):
    forecast = admitted.post(P + "/research/TEST-A/run").json()["forecast"]
    database = str(tmp_path / "test.sqlite3")
    released = datetime.now(UTC).isoformat()
    scoring.main([database, forecast["forecast_id"], "1", released, "official release 1"])
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"] == 1 and result["brier"] == pytest.approx((forecast["probability"] - 1) ** 2)
    # Repeating the same resolution is idempotent; a different one is refused.
    scoring.main([database, forecast["forecast_id"], "1", released, "official release 1"])
    assert json.loads(capsys.readouterr().out) == result
    with pytest.raises(SystemExit) as refused:
        scoring.main([database, forecast["forecast_id"], "0", released, "official release 1"])
    assert refused.value.code == 2 and "different resolution" in capsys.readouterr().err
    assert admitted.get(P + "/forecasts").json()["calibration"]["resolved"] == 1


def test_scoring_cli_refuses_bad_input(admitted, tmp_path, capsys):
    forecast = admitted.post(P + "/research/TEST-A/run").json()["forecast"]
    database = str(tmp_path / "test.sqlite3")
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    cases = [
        ([database, "fc_missing", "1", datetime.now(UTC).isoformat(), "src"], "No such record"),
        ([database, forecast["forecast_id"], "1", future, "src"], "already be public"),
        ([database, forecast["forecast_id"], "1", "2026-01-01T00:00:00", "src"], "timezone-aware"),
        ([database, forecast["forecast_id"], "1", "yesterday", "src"], "Resolution refused"),
        ([str(tmp_path / "absent.sqlite3"), "fc", "1", "2026-01-01T00:00:00+00:00", "src"], "does not exist"),
        ([database, forecast["forecast_id"], "2", "2026-01-01T00:00:00+00:00", "src"], "invalid choice"),
    ]
    for argv, message in cases:
        with pytest.raises(SystemExit) as refused:
            scoring.main(argv)
        assert refused.value.code == 2 and message in capsys.readouterr().err, message
    garbage = tmp_path / "not-a-ledger.sqlite3"
    garbage.write_bytes(b"this is not a database" * 100)
    with pytest.raises(SystemExit):
        scoring.main([str(garbage), "fc", "1", "2026-01-01T00:00:00+00:00", "src"])
    assert "not a readable SignalForge ledger" in capsys.readouterr().err


def test_inspect_files_reports_columns_and_hashes(dataset, capsys):
    folder = dataset[0]
    inspect_files.main([str(folder / "filings.csv"), str(folder / "prices.jsonl")])
    report = json.loads(capsys.readouterr().out)
    assert [r["file"] for r in report] == ["filings.csv", "prices.jsonl"]
    assert report[0]["columns"] == ["code", "day", "released", "text"]
    assert report[1]["columns"] == ["code", "day", "close", "sector"]
    assert report[0]["sha256"] == hashlib.sha256((folder / "filings.csv").read_bytes()).hexdigest()


def test_inspect_files_refuses_unusable_files(tmp_path, capsys):
    (tmp_path / "notes.txt").write_text("a,b\n")
    (tmp_path / "empty.csv").write_text("")
    (tmp_path / "list.jsonl").write_text("[1, 2]\n")
    (tmp_path / "blank.jsonl").write_text("\n\n")
    (tmp_path / "broken.jsonl").write_text("{not json}\n")
    for name in ("notes.txt", "empty.csv", "list.jsonl", "blank.jsonl", "broken.jsonl", "absent.csv"):
        with pytest.raises(SystemExit) as refused:
            inspect_files.main([str(tmp_path / name)])
        assert refused.value.code == 2 and "Could not inspect" in capsys.readouterr().err, name
