# SignalForge: project rules

SignalForge is a hackathon submission (PromptWaves) that is presented and shared publicly.
**Assume everything committed here will be read by strangers, forever.** Git history keeps a file
even after it is deleted, so a secret that is pushed once has leaked for good.

## HARD RULE: no secrets or private data in the repo

Never commit, paste into code, or write into docs:

- Desk keys (the `SIGNALFORGE_DESK_KEY` value or anything typed at the `serve.py` prompt), API keys,
  tokens, passwords, SSH or TLS keys, cookies.
- `.env` or any `.env.*` file except `.env.example`, which must keep every value empty or a placeholder.
- `data/`, which holds the official hackathon dataset, the `manifest.json` that describes it, and the
  SQLite ledger. Official files stay on the operator's machine. Only synthetic fixtures
  (`backend/tests/fixtures.py`, `examples/synthetic-walkthrough.json`) belong in Git.
- `*.sqlite*`, `*.db`, logs, screenshots or browser profiles from local runs.
- Personal details: real names, email addresses, usernames, machine-specific absolute paths
  (`C:\Users\...`, `/mnt/c/Users/...`, `/home/...`). Use paths relative to the project root.

Test keys such as `fixture` and `fixture-key` are allowed. They only unlock throwaway in-memory test
servers. Never reuse one as a real desk key.

If something sensitive is ever committed, stop and tell the user. Do not "fix" it with another commit,
because the history still holds it. The secret has to be rotated, and the history rewritten only with
the user's explicit approval.

## Before every commit

Run these from the project root and read the output. All of them must come back clean.

```bash
git status --short                      # nothing unexpected staged
git diff --cached --name-only           # no .env, data/, *.sqlite*, *.db, keys
git diff --cached -- . ':!CLAUDE.md' | grep -nIiE "(ghp_|github_pat_|sk-[A-Za-z0-9_-]{16}|sk-ant-|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30}|-----BEGIN|/mnt/[a-z]/Users/|C:\\\\Users\\\\|/home/)"
cd backend && ../.venv/bin/python -m ruff check . && ../.venv/bin/python -m pytest -q
```

The `grep` must print nothing. It skips `CLAUDE.md` only because this file spells out the patterns. Commits are authored under the GitHub noreply address, never a personal
email.

## Running the project

- Tests and lint, from `backend/`: `../.venv/bin/python -m pytest -q` and `../.venv/bin/python -m ruff check .`
- Real desk: `../.venv/bin/python serve.py`, then open `http://127.0.0.1:8000/`.
- Synthetic demo desk (temporary, deleted on exit): `../.venv/bin/python serve.py --demo`
- The frontend in `frontend/` is plain HTML, CSS and JS with no build step, served by FastAPI.
  Check edits with `node --check frontend/desk.js && node --check frontend/views.js && node --check frontend/signal.js`.
  `node --check` reads only its first file argument, so each file needs its own call.

See `README.md` for the API, the dataset manifest and the demo walkthrough.
