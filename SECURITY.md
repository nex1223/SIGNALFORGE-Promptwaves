# Security

SignalForge is an educational, paper-trading research desk. It holds no real money, no brokerage
connection, and no personal data. It runs as a single-operator server on the operator's own machine.

## Threat model

| Asset | Threat | Control |
|---|---|---|
| The desk (all reads and writes) | Someone other than the operator uses the API | Every `/api/v1` route except `/health` needs the `X-Desk-Key` header, compared in constant time. The launcher refuses keys shorter than 16 characters. |
| The desk key | Online guessing | After 30 failed attempts in a minute, every key check pauses for the rest of that minute, the correct key included, so a guess cannot be confirmed. |
| Forecasts and portfolio | A planted or instruction-like passage moves a forecast | Feed passages go through integrity checks. Unverified items stay unverified, and instruction-like text is quarantined. Neither can move a forecast, and tests cover both. |
| The audit trail | Records edited after the fact | SQLite triggers reject every `UPDATE` and `DELETE` on the ledger and document tables. Changes are new records. |
| The operator's machine | Path tricks in a dataset manifest | Manifest file names must match `^[A-Za-z0-9][A-Za-z0-9._ -]{0,150}\.(csv\|jsonl)$`, so no slashes or `..`. The HTTP API cannot supply an import path. |
| The browser session | Script injection, framing | Every rendered value is HTML-escaped. The page's CSP is `default-src 'none'` with same-origin scripts, styles, fonts and requests only, plus `frame-ancestors 'none'`. `X-Frame-Options: DENY`, `nosniff`, `no-referrer` and a restrictive `Permissions-Policy` are on every response. The key stays in tab memory, never in cookies or storage. |
| Server resources | Request flooding | Writes are limited to 60 a minute and bodies to 64 KiB, including chunked uploads. |
| Optional local model | Model output treated as fact | The adapter talks only to `127.0.0.1:11434`. It can only select existing evidence IDs, and it cannot publish facts or change forecasts or weights. |

SQL statements use placeholders for every outside value. There is no `eval`, `pickle`,
`subprocess` or shell call in the application.

## Out of scope

- **Multiple users.** There is one shared key and no per-user accounts or roles.
- **TLS.** The server speaks plain HTTP on `127.0.0.1`. If you expose the desk beyond your machine,
  for example through a tunnel for a live demo, put HTTPS in front of it, use a freshly generated
  key, and shut the tunnel down afterwards.
- **Multiple workers.** Rate limits live in one process. Run a single worker.

## Verification

- `pytest` covers authentication, the failed-key pause, body and write limits, over-posting,
  append-only storage, quarantine of untrusted feed items, JSON error bodies for unexpected
  failures and the frontend's public surface. GitHub Actions runs the suite on every push and pull
  request with a read-only token and actions pinned to full commit SHAs.
- Unexpected server errors answer with a generic JSON message and the request ID. The traceback
  stays in the server log.
- Dependencies are pinned exactly in `backend/constraints.txt`. `pip-audit` reported no known
  vulnerabilities on 9 December 2026. Re-run it before relying on that:
  `uv run --with pip-audit pip-audit -r backend/constraints.txt --no-deps`.
- `bandit` (Python static security analysis) reported no issues on the backend on the same date:
  `uv run --with bandit bandit -r backend/app backend/serve.py backend/demo.py`.
- The repository was checked for secrets, personal data, machine-specific paths and dangerous
  files before publication. `CLAUDE.md` lists the checks to repeat before every commit.

## Reporting a problem

Please report a vulnerability privately through this repository's **Security** tab
(**Report a vulnerability**), not in a public issue.
