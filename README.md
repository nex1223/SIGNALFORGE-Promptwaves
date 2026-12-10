# SignalForge

[![tests](https://github.com/nex1223/SIGNALFORGE-Promptwaves/actions/workflows/tests.yml/badge.svg)](https://github.com/nex1223/SIGNALFORGE-Promptwaves/actions/workflows/tests.yml)

**Only verified evidence moves the forecast.**

SignalForge is the PromptWaves paper research desk: a FastAPI backend with a browser frontend that the same server delivers. It follows a claim from an anonymised source passage through the Bull, Bear, Forensic and Judge roles to a versioned probability and a constrained paper portfolio. Every factual claim must match its exact source sentence. A rumour waits for corroboration, and text that tries to give the desk orders is quarantined. Neither can move a forecast, and the tests check both. A judge can release an event and retrieve both sides of the decision.

**Data status.** The supplied project material contained the blueprint and rules. The official market files, cutoff, horizon and target definition have yet to be supplied. A fresh desk reports `awaiting_dataset`. All numbers in the included walkthrough come from synthetic regression fixtures.

## For reviewers

### Five-minute tour

1. Start the synthetic demo desk from `backend/` (setup is under [Run the backend](#run-the-backend)): `../.venv/bin/python serve.py --demo`, or `..\.venv-win\Scripts\python.exe serve.py --demo` on Windows. Choose any key of 16 or more characters when asked.
2. Open `http://127.0.0.1:8000/`. Before you connect, the overview shows the saved synthetic walkthrough. A figure traces one source passage, `Revenue rose.`, through the Bull, Bear and Forensic readings and a Judge gate to TEST-A's 68% baseline forecast. Below it, three events meet the integrity gate. The verified release moves TEST-A to 57%. The unverified rumour and the instruction-like passage leave it at 57%. **Play the three events** replays them.
3. Select **Connect desk**, enter your key, open **Market shocks** and add the release yourself: entity TEST-A, passage `Borrowing costs rose.`, reference ID `fixture-event`, any new event ID. The result shows the move, the event passages and the audit receipt.
4. Run the tests and the linter from `backend/`: `../.venv/bin/python -m pytest -q` and `../.venv/bin/python -m ruff check .`.

### Claims and where they are checked

| Claim | Code | Test in `backend/tests/` |
| --- | --- | --- |
| Each factual claim quotes an exact sentence of an admitted source, with offsets, a record locator and a content hash. | `app/integrity.py` `verify` | `test_desk.py::test_citations_and_immutable_runs` |
| Instruction-like or hidden text is quarantined, an unverified allegation needs corroboration, and neither moves a forecast. | `app/integrity.py` `assess` | `test_desk.py::test_untrusted_feed_cannot_move_forecast` |
| A verified release creates a new, linked forecast version. Earlier reports and forecasts stay readable unchanged. | `app/shocks.py`, `app/research.py` | `test_desk.py::test_real_shock_immutable_and_scoped` |
| Primary sources that conflict at the same time make the Judge abstain instead of forecasting. | `app/integrity.py` `conflicting_claims`, `app/research.py` `judge` | `test_desk.py::test_disagreement_and_missing_target` |
| Flagged sources that share a five-word phrase are marked for review as possible coordination. | `app/integrity.py` `coordination` | `test_desk.py::test_coordination_and_denominator` |
| The ledger and document tables are append-only. | `app/store.py` `initialize` | `test_desk.py::test_citations_and_immutable_runs` |
| The paper portfolio respects position, sector, gross and drawdown limits, and falls back to cash when stress fails. | `app/portfolio.py` | `test_desk.py::test_portfolio_caps_and_stress`, `test_desk.py::test_drawdown_rejects_risky_allocation` |
| A forecast is scored only against an outcome released after it was made and not in the future. | `app/scoring.py` | `test_desk.py::test_released_outcomes_only` |
| A malformed official file is refused whole: nothing is stored, and no raw value is echoed back. | `app/ingest.py` | `test_ingest.py::test_malformed_files_are_refused_whole` |
| Repeated wrong keys pause every key check, the correct key included. | `app/main.py` `DeskBoundary` | `test_desk.py::test_repeated_wrong_keys_pause_every_key_check` |
| Requests without a key never count towards that pause, so another website cannot lock the operator out. | `app/main.py` `DeskBoundary` | `test_boundary.py::test_keyless_requests_never_pause_the_desk` |
| The desk answers only to loopback host names and configured ones, which stops DNS rebinding. | `app/main.py` `allowed_hosts` | `test_boundary.py::test_unknown_hosts_are_refused` |
| Every response, including errors and static files, carries the security headers. | `app/main.py` `DeskBoundary` | `test_boundary.py::test_every_response_carries_the_security_headers` |
| The figures the desk shows before you connect are the ones the engine produces. | `demo.py` | `test_frontend.py::test_saved_walkthrough_matches_the_engine` |
| The page may load and call only its own origin, and needs no inline code. | `app/main.py` `desk` | `test_frontend.py::test_frontend_starts_without_private_data`, `test_frontend.py::test_page_needs_no_inline_code` |

### What SignalForge does not claim

- No official results. The official dataset has yet to be supplied, so every figure here is synthetic.
- No measured calibration. Probabilities come from the documented heuristic under [Forecasts, risk and integrity](#forecasts-risk-and-integrity).
- No language model in the decision path. The default engine is deterministic Python with zero model calls. The optional local-model review cannot change facts, forecasts or weights.
- A limited English indicator vocabulary, and one operator with one shared key. See [SECURITY.md](SECURITY.md) for what is out of scope.
- No real money. All portfolio activity is simulated paper trading.

## Run the backend

Python 3.12 is the tested runtime. With the virtual environment already prepared, run these commands from the project root.

```bash
cd backend
../.venv/bin/python serve.py
```

The launcher asks for the private desk key without echoing it, then listens on `127.0.0.1:8000`. Add `--port 8080`, for example, if port 8000 is taken. The key needs at least 16 printable ASCII characters, because browsers send it in an HTTP header. `python3 -c "import secrets; print(secrets.token_urlsafe(18))"` generates a suitable one. Reuse that key in the `X-Desk-Key` header. The API reference at `http://127.0.0.1:8000/docs` works offline. The machine-readable schema is at `/openapi.json`.

For a clean Linux or WSL installation, start in the project root.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
../.venv/bin/python serve.py
```

For native Windows, start PowerShell in the project root with Python 3.12 installed.

```powershell
py -3.12 -m venv .venv-win
.\.venv-win\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
Set-Location backend
..\.venv-win\Scripts\python.exe serve.py
```

Use `requirements.txt` for the server alone. `requirements-dev.txt` also installs the test client and Pytest used by the walkthrough, and Ruff for linting. Both use the checked-in dependency constraints.

To skip the key prompt, export `SIGNALFORGE_DESK_KEY` in the shell that starts the server (see `.env.example`).

The desk answers only to the host names `127.0.0.1`, `localhost` and `[::1]`, which stops other websites from reaching it through DNS rebinding. To show it through a tunnel, add the tunnel's host name to `SIGNALFORGE_ALLOWED_HOSTS` (comma-separated) and read the tunnel advice in [SECURITY.md](SECURITY.md).

## Open the desk in a browser

The server that runs the API also serves the frontend. There is no build step: `frontend/` holds plain HTML, CSS and JavaScript, served at `/` and `/desk-assets/`. Its typefaces, Instrument Serif and IBM Plex Mono, are self-hosted in `frontend/fonts/` under the SIL Open Font License, with each family's licence text alongside. IBM Plex Mono is shipped byte-for-byte as published, because its licence reserves the name "Plex" for unmodified files. Instrument Serif is a Latin subset.

1. Start the server as above, then open `http://127.0.0.1:8000/`.
2. Before you connect, the desk shows a synthetic walkthrough, labeled as such, from `examples/synthetic-walkthrough.json`. It makes no API calls. On the overview, `frontend/signal.js` draws the signal-path figure in 3D with the Canvas 2D API and no libraries, and replays the three events. With reduced motion, the figure is a still frame and the events stay in their final state. Every figure and label is also in the page text.
3. Select **Connect desk** and enter the key you chose at startup. The key is held in memory for that tab only. It is not written to cookies or storage. Reloading the page or selecting **Disconnect** clears it.

The six views are Overview, Research, Forecasts, Portfolio, Market shocks and Dataset. A fresh desk shows empty states until the dataset is admitted. The Dataset view has the **Ingest local manifest** action. The page's Content Security Policy allows only same-origin scripts, styles, fonts and requests, so the desk makes no external calls.

To try the full interface before official data arrives, start an isolated synthetic desk from `backend/`.

```bash
../.venv/bin/python serve.py --demo
```

`--demo` seeds a temporary, writable database with the TEST-A and TEST-B fixtures, runs research and a rebalance, and deletes everything on exit. It never touches `data/`. Connect with your key and open **Market shocks**. Select **Add feed item**, choose TEST-A, enter the passage `Borrowing costs rose.` and the reference ID `fixture-event`, and use any new event ID. TEST-A's forecast moves from 68% to 57%. TEST-B moves the same way, because the fixture event names both entities. The result links to the event passage receipts and the audit receipt. The Research view's **Open receipt** links show the exact source passage, its locator and its hash for each claim.

On Windows, run the same commands with `..\.venv-win\Scripts\python.exe`.

## Try the judge walkthrough

Run these from `backend/` in WSL. The demo creates a temporary SQLite database, exercises the HTTP application and deletes only its own temporary directory on exit. It works before official data arrives.

```bash
../.venv/bin/python demo.py
../.venv/bin/python -m pytest -q
../.venv/bin/python -m ruff check .
```

In the saved run, a synthetic verified event moved TEST-A's forecast from 68% to 57%. The unverified fraud allegation and the quarantined instruction both left it at 57%. The paper portfolio held 20% and 15% across two fixture entities in one sector, with 65% in cash. The output includes a source receipt, the precise synthetic target, the model version and an audit ID for each event. [Walkthrough output](examples/synthetic-walkthrough.json)

## Admit the official files

Keep the official research-only files in an operator-controlled local directory. The default is `data/official/` under the project root. Alternatively set `SIGNALFORGE_DATASET` to its absolute path. Store the ledger outside version control in the default `data/signalforge.sqlite3` or select a path with `SIGNALFORGE_DB`. The HTTP client cannot supply an import path, URL, cutoff, trust designation or portfolio limit.

1. Select only the provided research files. Keep hidden outcomes outside the research directory. Preserve the anonymous entity codes and shifted times.
2. From `backend/`, run `../.venv/bin/python -m app.inspect_files PATH_TO_FILE` for the approved CSV or JSON Lines files. It prints column names and SHA-256 hashes. The helper accepts multiple explicit paths.
3. Create `manifest.json` alongside the files using the contract below. Copy the cutoff, its source, the target, benchmark and horizon from the official material. Omit `target` until the target is known.
4. Call `POST /api/v1/dataset/ingest` with the desk key. `GET /api/v1/dataset/status` returns the imported data dictionary, observed columns, mapping, hashes, counts and cutoff. A rejected import rolls back the documents and returns a request ID and rejection audit ID.

The following is a template. Replace every bracketed value from the official material. Set an ordinal cutoff to a JSON integer, or select `iso8601` for timezone-aware timestamps and dates. The field names on the left belong to SignalForge's adapter.

```json
{
  "schema_version": 1,
  "dataset_id": "<official dataset identifier>",
  "clock": "ordinal",
  "cutoff": "<replace with official cutoff>",
  "cutoff_source": "<official file and section>",
  "files": [{
    "file": "<approved research file>.csv",
    "sha256": "<64 lowercase hex characters>",
    "source_type": "<source type from the supplied files>",
    "admission": "primary",
    "columns": {
      "entity": "<anonymous entity column>",
      "time": "<dataset event time column>",
      "available": "<dataset publication or availability time column>",
      "passage": "<exact source passage column>"
    }
  }]
}
```

| Mapping | Meaning |
| --- | --- |
| `columns.entity`, `columns.time` | Required for each source. All files use the same dataset clock. |
| `columns.available` | Map a separate publication time whenever supplied. Omit only if event time is also the release time. Both times must be at or before the cutoff for historical admission. |
| `columns.passage`, `columns.close` | Map at least one. A close must be finite and between 1e-12 and 1e15 in supplied units. The receipt records the original row and column. |
| `columns.source_id`, `columns.sector` | Optional stable record identity and dataset sector. Without a reliable sector, the asset is ineligible for allocation. |
| `primary`, `secondary` | The operator maps primary records and unverified feeds separately. Every passage still goes through the integrity checks. |
| `judge_reference` | Optional judging material explicitly authorised for release. Assign a supplied event ID via `columns.source_id` for live corroboration. Only matching ID, exact text and entity can release it. Other affected entities must be linked by the supplied rows. |

An optional `target` object has fields `kind` (`positive_return` or `outperformance`), `definition`, `benchmark`, `horizon` and `source_locator`. Other target types need an adapter. The importer accepts UTF-8 CSV with a header or JSON Lines with flat, consistent column names. Blank lines in JSON Lines files are ignored, and record numbers still follow the file's line numbers. A source file is limited to 64 MiB and a passage to 12,000 characters. For packaged documents or additional formats, extract reviewable passages into an approved table with meaningful source identifiers before admission. Keep the official originals for provenance review.

Replaying the same manifest verifies the file hashes and returns the original receipt. A changed dataset needs its own SQLite ledger. Corrections and releases create new records.

## Research and API

```mermaid
flowchart LR
    A[Approved local files] --> B[Cutoff and hash checks]
    B --> C[Immutable source ledger]
    C --> D[Bull / Bear / Forensic]
    D --> E[Passage verifier and Judge]
    E --> F[Forecast registry]
    F --> G[Paper portfolio and stress checks]
    H[Judge feed] --> I[Integrity and release checks]
    I --> D
```

Every API route below is under `/api/v1`. Responses include `X-Request-ID`. Reads and writes require the desk key except for health.

| Method and route | Result |
| --- | --- |
| `GET /health` | Service and storage availability |
| `POST /dataset/ingest`, `GET /dataset/status` | Local admission, data dictionary and cutoff |
| `POST /research/{entity_code}/run` | Three perspectives, judge decision, simple explanation, price evidence, coverage and forecast or abstention |
| `GET /research?entity_code=…&view=…` | Latest report for an entity, or `null` before its first run |
| `GET /research/{run_id}` | Immutable report for a specific evidence snapshot |
| `GET /evidence/{claim_id}`, `GET /documents/{evidence_id}` | Exact passages, offsets on the claim, source identity, row/column locator and content hash |
| `POST /research/{run_id}/model-review` | Optional local-model assessment of an existing report |
| `GET /forecasts`, `GET /forecasts/{forecast_id}` | Paginated registry, optionally filtered by `entity_code` and `view`, with calibration sample size, Brier score and any separate resolution |
| `POST /portfolio/rebalance`, `GET /portfolio/current` | Recorded weights, caps, exclusions, cash, turnover and historical stress |
| `POST /shocks`, `GET /shocks/{shock_id}` | Before/after reports and portfolios, integrity findings, related primary evidence and latency |
| `GET /shocks` | Paginated list of recorded shocks, newest first, with integrity status and affected entities |
| `GET /audit/{audit_id}` | Operation, request ID and timestamp |

The default research view is `live`. Pass `?view=historical` to reproduce cutoff-only research. Claims have a status and evidence IDs. Coverage divides supported facts by all proposed facts, including rejected and contradicted ones. A zero denominator returns `null`. Reports give the complete snapshot IDs and the subset examined. Analysts take up to 96 admissible and 96 flagged sources, rotate among source types by recency and examine up to four sentences per source. Price stress uses the full admitted price history.

For an official run, ingest, run research on the desired entity codes, then rebalance. Post a judge item with this shape. Replace the fields with supplied values. An event without a reference remains unverified or quarantined. Reusing an event ID with the same body returns the same audit trail.

```json
{"event_id":"<unique judge event ID>","entity_code":"<admitted code>","passage":"<exact judge text>","reference_id":"<optional approved event ID>"}
```

## Forecasts, risk and integrity

The default research engine is local deterministic Python, `signalforge-rules/1.0`, using the extractive policy `extractive-tribunal/1.0`. The Bull and Bear roles independently propose directional statements. The Forensic role inspects neutral claims and flagged sources. The verifier checks the full source sentence, offsets and meaning supported by its indicator rule. The Judge compares the most recent supported observation for each indicator and the latest pair of consistent prices. Credible dissent stays visible. Same-time conflicts on the same indicator, conflicting closes or a balanced score cause abstention.

For directional indicators and the price sign, the heuristic uses `score = sum(signs) / (count + 2)` and `P = round(0.5 + 0.35 * score, 2)`. A changed decision basis creates a linked probability record. The English indicator vocabulary is limited. These probabilities have no measured calibration on official outcomes. Only after an authorised binary outcome has been publicly released can the operator resolve a previous forecast from the local CLI.

```text
python -m app.scoring DATABASE FORECAST_ID 0_OR_1 RELEASE_TIME_WITH_TIMEZONE OFFICIAL_SOURCE_LOCATOR
```

The scorer rejects releases preceding the forecast and future release times. Resolutions are append-only. New forecasts close for that entity in this single-target ledger after resolution. The registry reports mean squared probability error across resolved forecasts and its sample count.

The paper engine ranks eligible entities by favorable probability, breaking ties by entity code. Demo settings cap each position at 20%, each sector at 35%, total invested at 80% and historical drawdown at 10%. Configure the four fractions via the server-side JSON environment variable `SIGNALFORGE_LIMITS` with keys `position`, `sector`, `gross` and `max_drawdown`. Stress replays buy-and-hold positions and cash over matching supplied close dates. If the combined history is incomplete or drawdown breaches the configured limit, the proposal is recorded and the published allocation is cash. Stress results describe the supplied history. Sharpe and live returns are unavailable.

Source text has no tool permissions. The desk bounds writes to 60 per minute per server process and request bodies to 64 KiB. After 30 failed key attempts within a minute, it pauses every key check, the correct key included, until the minute has passed. Only requests that present a key count, so a web page that fires keyless requests at the desk cannot lock the operator out. Requests for any host name other than the loopback names and `SIGNALFORGE_ALLOWED_HOSTS` are refused. Run a single worker for this shared judging desk. SQLite serialises writes and rejects updates and deletes to ledger records. The local operator controls the files and configuration. The shared desk key grants access to the whole desk. Private data, credentials and the database belong outside Git. [SECURITY.md](SECURITY.md) describes the threat model, the controls and how to report a problem.

## Model and tooling disclosure

OpenAI Codex implemented the backend and the original browser frontend. Claude Code redesigned the frontend and added the overview's signal-path figure and event replay, the reviewer guide and the walkthrough consistency test. It also hardened the HTTP boundary (host checks, the keyless-request lockout fix, headers on every response, bounded offsets), added tests for the boundary, the importer's rejections and the operator tools, set up linting and a secret scan in CI, and fixed the high-contrast rendering. The frontend is dependency-free HTML, CSS and JavaScript. Python, FastAPI, Pydantic, SQLite, Uvicorn and Pytest are the principal dependencies. The default workflow makes zero paid or external model calls.

An optional review path uses an already-running local Ollama GGUF model. Configure local-only Ollama, then set `SIGNALFORGE_LOCAL_MODEL` to its installed model tag. The adapter connects only to loopback, verifies local model metadata, sends bounded passages as quoted data and accepts schema-validated selections of existing evidence IDs. Each role gets one repair attempt for invalid output. The optional model review has a separate receipt and cannot publish facts or alter forecasts or portfolio weights. The adapter was tested with controlled responses. No live model inference or official performance result is claimed. [Ollama chat API](https://docs.ollama.com/api/chat) · [Ollama local-only configuration](https://docs.ollama.com/faq)

**Educational use.** SIGNALFORGE is an educational research prototype. Its outputs are not investment advice, recommendations, or promises of returns. All portfolio activity is simulated paper trading. Forecasts are uncertain and may be wrong.

## License

Copyright (c) 2026 nex1223. All rights reserved. This repository is public for hackathon judging and viewing only. No licence to copy, modify, distribute or reuse it is granted. See [LICENSE](LICENSE). The fonts in `frontend/fonts/` keep their own SIL Open Font License.
