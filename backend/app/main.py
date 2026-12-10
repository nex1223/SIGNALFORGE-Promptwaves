import hashlib
import hmac
import html
import json
import logging
import os
import re
import sqlite3
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import APIKeyHeader
from starlette.datastructures import Headers

from .ingest import ingest
from .model_review import review
from .models import DISCLOSURE, Limits, ShockInput
from .portfolio import rebalance
from .research import citations, lookup, run
from .scoring import scores
from .shocks import shock
from .store import Problem, append, audit, digest, get, initialize, latest, transaction, uid

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("signalforge")
PREFIX = "/api/v1"
MAX_BODY = 64 * 1024
# Pagination offsets past this would overflow SQLite's 64-bit integers; no ledger gets near it.
MAX_OFFSET = 1_000_000_000
AUTH = APIKeyHeader(name="X-Desk-Key", auto_error=False)
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
HOST = re.compile(r"(?:\[([0-9a-f:.]+)\]|([a-z0-9.-]+))(?::[0-9]{1,5})?")
SECURITY_HEADERS = [
    (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"), (b"x-frame-options", b"DENY"),
    (b"cross-origin-opener-policy", b"same-origin"), (b"cross-origin-resource-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()")]
# Responses without a policy of their own (JSON, assets, errors) run no content and cannot be framed.
# This also covers the copy of index.html under /desk-assets/, which must not escape the page's CSP.
FALLBACK_POLICY = b"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


def allowed_hosts(configured=None):
    """Host names the desk answers to: loopback plus any configured extras, such as a tunnel's name.

    Everything else is refused, which stops DNS rebinding. A rebinding page's requests carry the
    attacker's host name, never a loopback one, so loopback names are always safe to allow.
    """
    names = configured if configured is not None else os.environ.get("SIGNALFORGE_ALLOWED_HOSTS", "").split(",")
    return frozenset(LOCAL_HOSTS) | {name.strip().lower().strip("[]") for name in names if name.strip()}


def host_name(value):
    """The lower-case name in a Host header, without brackets or port, or None when malformed."""
    match = HOST.fullmatch(value.strip().lower())
    return match and (match[1] or match[2])


class DeskBoundary:
    """Check the host and authenticate before reading bodies. Bound chunked transfers as well as declared lengths."""
    def __init__(self, app, key, hosts, mutations_per_minute, failed_keys_per_minute):
        self.app = app
        # Compare fixed-length digests, so response timing cannot reveal the key's length either.
        self.key = hashlib.sha256(key.encode()).digest() if key else None
        self.hosts = hosts
        self.limit = mutations_per_minute
        self.window = deque()
        # Failed key attempts across the whole desk. Past the limit every key check pauses for the
        # rest of the minute, the correct key included; otherwise a 200 would confirm a guess.
        self.failed_limit = failed_keys_per_minute
        self.failures = deque()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uid("req")
        scope.setdefault("state", {})["request_id"] = request_id
        headers = Headers(scope=scope)
        path = scope["path"]

        started = False

        async def respond(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                sent = list(message.get("headers", []))
                extra = [(b"x-request-id", request_id.encode()), *SECURITY_HEADERS]
                if all(name.lower() != b"content-security-policy" for name, _ in sent):
                    extra.append((b"content-security-policy", FALLBACK_POLICY))
                message["headers"] = sent + extra
            await send(message)

        async def reject(code, detail):
            response = JSONResponse({"error": detail, "request_id": request_id}, status_code=code)
            await response(scope, receive, respond)

        async def forward(body_receive):
            # Unexpected errors still answer in JSON with the request ID and security headers.
            # The traceback goes to the server log only.
            try:
                await self.app(scope, body_receive, respond)
            except Exception:
                LOG.exception("Unhandled error request_id=%s", request_id)
                if started:
                    raise
                await reject(500, "Unexpected server error. Quote the request ID when reporting it.")

        # A page on another site can point its own host name at 127.0.0.1 and then read this desk as
        # same-origin. Its requests still carry that host name, so only known names are served.
        if host_name(headers.get("host", "")) not in self.hosts:
            return await reject(400, "Unknown host. Add it to SIGNALFORGE_ALLOWED_HOSTS to serve it.")
        if path.startswith(PREFIX) and path != PREFIX + "/health":
            keys = headers.getlist("x-desk-key")
            if not self.key:
                return await reject(503, "Configure a desk key to enable access.")
            # A request without a key is no guess. Other sites can make the browser send those (a
            # no-cors fetch or a CORS preflight) but can never attach a key, so counting them would
            # let any web page pause the desk for its operator.
            if not keys:
                return await reject(401, "Desk authentication required.")
            current = time.monotonic()
            while self.failures and self.failures[0] <= current - 60:
                self.failures.popleft()
            if len(self.failures) >= self.failed_limit:
                return await reject(429, "Too many failed key attempts. Try again in one minute.")
            offered = hashlib.sha256(keys[0].encode("latin-1")).digest()
            if len(keys) != 1 or not hmac.compare_digest(offered, self.key):
                self.failures.append(current)
                return await reject(401, "Desk authentication required.")
        if scope["method"] in {"POST", "PUT", "PATCH"}:
            if not path.startswith(PREFIX + "/"):
                return await reject(404, "Unknown operation.")
            current = time.monotonic()
            while self.window and self.window[0] <= current - 60:
                self.window.popleft()
            if len(self.window) >= self.limit:
                return await reject(429, "Write rate limit reached. Try again in one minute.")
            self.window.append(current)
            size = headers.get("content-length")
            if size and (not size.isascii() or not size.isdecimal() or len(size) > 10 or int(size) > MAX_BODY):
                return await reject(413, "Request body exceeds the size limit.")
            body = bytearray()
            while True:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return None
                body.extend(event.get("body", b""))
                if len(body) > MAX_BODY:
                    return await reject(413, "Request body exceeds the size limit.")
                if not event.get("more_body", False):
                    break
            if path != PREFIX + "/shocks" and bytes(body).strip() not in (b"", b"{}"):
                return await reject(422, "This operation takes no request body.")
            delivered = False

            async def replay():
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            return await forward(replay)
        return await forward(receive)


def create_app(database=None, dataset_dir=None, key=None, limits=None, mutations_per_minute=60,
               failed_keys_per_minute=30, hosts=None):
    database = Path(database or os.environ.get("SIGNALFORGE_DB", ROOT / "data" / "signalforge.sqlite3"))
    dataset_dir = Path(dataset_dir or os.environ.get("SIGNALFORGE_DATASET", ROOT / "data" / "official"))
    key = key if key is not None else os.environ.get("SIGNALFORGE_DESK_KEY")
    limits = limits or Limits.model_validate_json(os.getenv("SIGNALFORGE_LIMITS", "{}"))

    @asynccontextmanager
    async def lifespan(app):
        initialize(database)
        yield

    app = FastAPI(title="SignalForge Research Desk", version="1.0", description=DISCLOSURE, lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    app.add_middleware(DeskBoundary, key=key, hosts=allowed_hosts(hosts), mutations_per_minute=mutations_per_minute,
                       failed_keys_per_minute=failed_keys_per_minute)
    protected = [Depends(AUTH)]

    def error(req, status, message):
        return JSONResponse({"error": message, "request_id": req.state.request_id}, status_code=status)

    @app.exception_handler(Problem)
    async def domain_error(req: Request, exc: Problem):
        problem = {"error": exc.message, "request_id": req.state.request_id}
        if getattr(exc, "audit_id", None):
            problem["audit_id"] = exc.audit_id
        return JSONResponse(problem, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(req: Request, exc: RequestValidationError):
        return error(req, 422, "Invalid request. Check the OpenAPI schema.")

    @app.exception_handler(sqlite3.OperationalError)
    async def database_error(req: Request, exc: sqlite3.OperationalError):
        LOG.error("Storage operation failed request_id=%s code=%s", req.state.request_id,
                  getattr(exc, "sqlite_errorname", "unknown"))
        return error(req, 503, "Storage is unavailable. Retry later.")

    assets = ROOT / "frontend"
    app.mount("/desk-assets", StaticFiles(directory=assets), name="desk-assets")

    @app.get("/", include_in_schema=False)
    def desk():
        return FileResponse(assets / "index.html", headers={"Content-Security-Policy":
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    @app.get("/desk-sample.json", include_in_schema=False)
    def sample():
        return FileResponse(ROOT / "examples" / "synthetic-walkthrough.json")

    @app.get("/docs", response_class=HTMLResponse, include_in_schema=False)
    def api_reference():
        rows = "".join(f"<tr><td>{method.upper()}</td><td><code>{html.escape(path)}</code></td>"
                       f"<td>{html.escape(operation['summary'])}</td></tr>"
                       for path, methods in app.openapi()["paths"].items() for method, operation in methods.items())
        return HTMLResponse("<!doctype html><html lang='en'><meta charset='utf-8'><title>SignalForge API</title>"
                            "<h1>SignalForge API</h1><p>Send the private desk key in the X-Desk-Key header. "
                            "Health is public.</p><p><a href='/openapi.json'>OpenAPI schema</a></p>"
                            "<table><thead><tr><th>Method</th><th>Path</th><th>Operation</th></tr></thead>"
                            "<tbody>" + rows + "</tbody></table><p>" + DISCLOSURE + "</p></html>",
                            headers={"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"})

    @app.get(PREFIX + "/health")
    def health():
        with transaction(database) as db:
            db.execute("SELECT 1 FROM ledger LIMIT 1").fetchone()
        return {"status": "ok", "service": "signalforge", "paper_only": True}

    @app.post(PREFIX + "/dataset/ingest", dependencies=protected)
    def admit(request: Request):
        try:
            with transaction(database, write=True) as db:
                return ingest(db, dataset_dir, request.state.request_id)
        except Problem as exc:
            with transaction(database, write=True) as db:
                exc.audit_id = audit(db, "dataset.rejected", request.state.request_id, exc.message)
            raise

    @app.get(PREFIX + "/dataset/status", dependencies=protected)
    def status():
        with transaction(database) as db:
            return latest(db, "manifest") or {"status": "awaiting_dataset", "cutoff": None, "target": None,
                                               "files": [], "entities": []}

    @app.get(PREFIX + "/research", dependencies=protected)
    def latest_research(entity_code: str, view: Literal["live", "historical"] = "live"):
        with transaction(database) as db:
            return latest(db, "run_" + view, entity_code)

    @app.post(PREFIX + "/research/{entity_code}/run", dependencies=protected)
    def research(entity_code: str, request: Request, view: Literal["live", "historical"] = "live"):
        with transaction(database, write=True) as db:
            return run(db, entity_code, view, request.state.request_id)

    @app.get(PREFIX + "/research/{run_id}", dependencies=protected)
    def report(run_id: str):
        with transaction(database) as db:
            return lookup(db, ("run_historical", "run_live"), run_id)

    @app.post(PREFIX + "/research/{run_id}/model-review", dependencies=protected)
    def model_review(run_id: str, request: Request):
        model = os.getenv("SIGNALFORGE_LOCAL_MODEL")
        review_id = "review_" + digest([run_id, model, "citation-selection/1"])[:32]
        with transaction(database) as db:
            report = lookup(db, ("run_historical", "run_live"), run_id)
            prior = latest(db, "model_review", review_id)
        if prior:
            return prior
        result = review(report, model)
        with transaction(database, write=True) as db:
            prior = latest(db, "model_review", review_id)
            if prior:
                return prior
            result["audit_id"] = audit(db, "research.model_review", request.state.request_id)
            result["review_id"] = review_id
            if any(role["status"] != "completed" for role in result["roles"].values()):
                result["retryable"] = True
                return result
            return append(db, "model_review", review_id, result, review_id)

    @app.get(PREFIX + "/evidence/{claim_id}", dependencies=protected)
    def evidence_receipt(claim_id: str):
        with transaction(database) as db:
            return citations(db, claim_id)

    @app.get(PREFIX + "/documents/{evidence_id}", dependencies=protected)
    def document(evidence_id: str):
        with transaction(database) as db:
            row = db.execute("SELECT body FROM documents WHERE id=? AND origin IN ('dataset','live')",
                             (evidence_id,)).fetchone()
            if row is None:
                raise Problem(404, "No released passage has this evidence ID.")
            return json.loads(row[0])

    @app.get(PREFIX + "/forecasts", dependencies=protected)
    def forecasts(limit: Annotated[int, Query(ge=1, le=200)] = 50,
                  offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0, entity_code: str | None = None,
                  view: Literal["live", "historical"] | None = None):
        # One fixed statement; a filter left as NULL matches every row.
        params = {"entity": entity_code, "kind": "forecast_" + view if view else None,
                  "limit": limit, "offset": offset}
        with transaction(database) as db:
            rows = db.execute("SELECT body FROM ledger WHERE kind IN ('forecast_live','forecast_historical') "
                              "AND (:entity IS NULL OR entity = :entity) AND (:kind IS NULL OR kind = :kind) "
                              "ORDER BY seq DESC LIMIT :limit OFFSET :offset", params)
            count = db.execute("SELECT COUNT(*) FROM ledger WHERE kind IN ('forecast_live','forecast_historical') "
                               "AND (:entity IS NULL OR entity = :entity) AND (:kind IS NULL OR kind = :kind)",
                               params).fetchone()[0]
            return {"forecasts": [json.loads(r[0]) for r in rows], "total": count, "calibration": scores(db),
                    "disclosure": DISCLOSURE}

    @app.get(PREFIX + "/forecasts/{forecast_id}", dependencies=protected)
    def forecast(forecast_id: str):
        with transaction(database) as db:
            record = lookup(db, ("forecast_live", "forecast_historical"), forecast_id)
            res = db.execute("SELECT body FROM ledger WHERE kind='resolution' AND id=?", ("res_" + forecast_id,)).fetchone()
            return {**record, "resolution": json.loads(res[0]) if res else None}

    @app.post(PREFIX + "/portfolio/rebalance", dependencies=protected)
    def allocate(request: Request):
        with transaction(database, write=True) as db:
            return rebalance(db, limits, request.state.request_id)

    @app.get(PREFIX + "/portfolio/current", dependencies=protected)
    def portfolio():
        with transaction(database) as db:
            return latest(db, "portfolio") or {"status": "awaiting_rebalance", "positions": [],
                                                "limits": limits.model_dump(), "paper_only": True,
                                                "disclosure": DISCLOSURE}

    @app.get(PREFIX + "/shocks", dependencies=protected)
    def list_shocks(limit: Annotated[int, Query(ge=1, le=100)] = 30,
                    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0):
        with transaction(database) as db:
            total = db.execute("SELECT COUNT(*) FROM ledger WHERE kind='shock'").fetchone()[0]
            rows = db.execute("""SELECT id, json_extract(body,'$.event_id') AS event_id,
                                 json_extract(body,'$.integrity_status') AS status,
                                 json_extract(body,'$.affected_entities') AS entities
                                 FROM ledger WHERE kind='shock' ORDER BY seq DESC LIMIT ? OFFSET ?""", (limit, offset))
            return {"total": total, "shocks": [{"shock_id": row["id"], "event_id": row["event_id"],
                    "integrity_status": row["status"], "affected_entities": json.loads(row["entities"])} for row in rows]}

    @app.post(PREFIX + "/shocks", dependencies=protected)
    def add_shock(item: ShockInput, request: Request):
        with transaction(database, write=True) as db:
            return shock(db, item, limits, request.state.request_id)

    @app.get(PREFIX + "/shocks/{shock_id}", dependencies=protected)
    def show_shock(shock_id: str):
        with transaction(database) as db:
            return get(db, "shock", shock_id)

    @app.get(PREFIX + "/audit/{audit_id}", dependencies=protected)
    def show_audit(audit_id: str):
        with transaction(database) as db:
            return get(db, "audit", audit_id)

    return app


app = create_app()
