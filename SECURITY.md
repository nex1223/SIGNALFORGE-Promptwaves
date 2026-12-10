# Security

SignalForge is an educational, paper-trading research desk. It holds no real money, no brokerage
connection, and no personal data. It runs as a single-operator server on the operator's own machine.

## Threat model

| Asset | Threat | Control |
| --- | --- | --- |
| The desk (all reads and writes) | Someone other than the operator uses the API | Every `/api/v1` route except `/health` needs the `X-Desk-Key` header. Both sides are hashed to fixed-length digests and compared in constant time, so timing reveals neither the key nor its length. The launcher refuses keys shorter than 16 characters or outside printable ASCII. |
| The desk, from a web page the operator visits | DNS rebinding: a page points its own host name at `127.0.0.1` and then reads the desk as same-origin | The desk answers only to `127.0.0.1`, `localhost` and `[::1]`, plus names listed in `SIGNALFORGE_ALLOWED_HOSTS`. Any other `Host` header, or none, gets `400` before anything else runs. No CORS grant is ever made. |
| The desk key | Online guessing | After 30 failed attempts in a minute, every key check pauses for the rest of that minute, the correct key included, so a guess cannot be confirmed. Only requests that present a key count. Other websites can make a browser send keyless requests (a `no-cors` fetch, a CORS preflight) but can never attach a key, so they cannot trigger the pause and lock the operator out. |
| Forecasts and portfolio | A planted or instruction-like passage moves a forecast | Feed passages go through integrity checks. Unverified items stay unverified, and instruction-like text is quarantined. Neither can move a forecast, and tests cover both. |
| The audit trail | Records edited after the fact | SQLite triggers reject every `UPDATE` and `DELETE` on the ledger and document tables. Changes are new records. |
| The operator's machine | Path tricks in a dataset manifest | Manifest file names must match `^[A-Za-z0-9][A-Za-z0-9._ -]{0,150}\.(csv\|jsonl)$`, so no slashes or `..`. The HTTP API cannot supply an import path. |
| The browser session | Script injection, framing | Every rendered value is HTML-escaped. The page's CSP is `default-src 'none'` with same-origin scripts, styles, fonts and requests only, plus `frame-ancestors 'none'`, and a test keeps the page free of inline code so the policy never needs `'unsafe-inline'`. Every other response, including JSON, errors and the copy of `index.html` under `/desk-assets/`, carries `default-src 'none'`. `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy` (both `same-origin`) and a restrictive `Permissions-Policy` are on every response. The launcher sends no `Server` banner. The key stays in tab memory, never in cookies or storage. |
| Server resources | Request flooding | Writes are limited to 60 a minute and bodies to 64 KiB, including chunked uploads. Pagination offsets are bounded, so no query can overflow SQLite's integers. |
| Displayed identifiers | Look-alike event IDs | Event, entity and reference IDs refuse control and invisible formatting characters such as bidi overrides. Passages keep them, because the integrity gate quarantines hidden text. |
| Optional local model | Model output treated as fact | The adapter talks only to `127.0.0.1:11434`. It can only select existing evidence IDs, and it cannot publish facts or change forecasts or weights. |

SQL statements use placeholders for every outside value. There is no `eval`, `pickle`,
`subprocess` or shell call in the application.

## Out of scope

- **Multiple users.** There is one shared key and no per-user accounts or roles.
- **TLS.** The server speaks plain HTTP on `127.0.0.1`. If you expose the desk beyond your machine,
  for example through a tunnel for a live demo, put HTTPS in front of it, add the tunnel's host name
  to `SIGNALFORGE_ALLOWED_HOSTS`, use a freshly generated key, and shut the tunnel down afterwards.
- **Multiple workers.** Rate limits live in one process. Run a single worker.

## Verification

- `pytest` covers authentication, the failed-key pause and why keyless requests never trigger it,
  host checks, the security headers on every kind of response, body, write and pagination limits,
  over-posting, hidden characters in identifiers, append-only storage, quarantine of untrusted feed
  items, rejection of malformed official files without echoing their contents, JSON error bodies
  for unexpected and storage failures, the operator command-line tools and the frontend's public
  surface. `backend/tests/test_boundary.py` holds the HTTP boundary tests.
- GitHub Actions runs on every push and pull request with a read-only token and actions pinned to
  full commit SHAs. It scans for secrets and machine paths, lints with Ruff (including its Bandit
  security rules and checks for hidden characters in source), runs the tests and checks the
  frontend's syntax.
- Unexpected server errors answer with a generic JSON message and the request ID. The traceback
  stays in the server log.
- Dependencies are pinned exactly in `backend/constraints.txt`. `pip-audit` reported no known
  vulnerabilities on 10 December 2026. Re-run it before relying on that:
  `uv run --with pip-audit pip-audit -r backend/constraints.txt --no-deps`.
- `bandit` (Python static security analysis) reported no issues, with no suppressions, on the same date:
  `uv run --with bandit bandit -r backend/app backend/serve.py backend/demo.py`.
- The integrity patterns were timed against pathological 12,000-character passages, the longest a
  feed item may be. All run in linear time, and the slowest case took about 40 ms.
- The repository was checked for secrets, personal data, machine-specific paths and dangerous
  files before publication. `CLAUDE.md` lists the checks to repeat before every commit.

## Reporting a problem

Please report a vulnerability privately through this repository's **Security** tab
(**Report a vulnerability**), not in a public issue.
