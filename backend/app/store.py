import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .models import Evidence


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def uid(prefix):
    return prefix + "_" + uuid4().hex


def now():
    return datetime.now(UTC).isoformat()


def initialize(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with transaction(path, write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS ledger(
            seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
            entity TEXT NOT NULL, body TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_kind ON ledger(kind,entity,seq)")
        db.execute("""CREATE TABLE IF NOT EXISTS documents(
            id TEXT PRIMARY KEY, entity TEXT NOT NULL, origin TEXT NOT NULL,
            body TEXT NOT NULL, raw_record TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS by_entity ON documents(entity,origin)")
        for table in ("ledger", "documents"):
            for op in ("UPDATE", "DELETE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_{table}_{op}
                    BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'append-only'); END""")


@contextmanager
def transaction(path, write=False):
    db = sqlite3.connect(path, isolation_level=None, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def append(db, kind, identifier, body, entity=""):
    db.execute("INSERT INTO ledger(id,kind,entity,body) VALUES(?,?,?,?)",
               (identifier, kind, entity, encode(body)))
    return body


def get(db, kind, identifier):
    row = db.execute("SELECT body FROM ledger WHERE kind=? AND id=?", (kind, identifier)).fetchone()
    if row is None:
        raise Problem(404, f"No such {kind}.")
    return json.loads(row[0])


def latest(db, kind, entity=""):
    row = db.execute("SELECT body FROM ledger WHERE kind=? AND entity=? ORDER BY seq DESC LIMIT 1",
                     (kind, entity)).fetchone()
    return json.loads(row[0]) if row else None


def put_document(db, doc: Evidence, raw, origin):
    db.execute("INSERT INTO documents VALUES(?,?,?,?,?)",
               (doc.evidence_id, doc.entity_code, origin, encode(doc.model_dump()), encode(raw)))


def evidence(db, entity, view):
    origins = ("dataset", "live" if view == "live" else "dataset")
    rows = db.execute("SELECT body FROM documents WHERE entity=? AND origin IN (?,?) ORDER BY id",
                      (entity, *origins))
    return [Evidence.model_validate_json(row[0]) for row in rows]


def audit(db, action, request_id, detail=None):
    aid = uid("audit")
    append(db, "audit", aid, {"audit_id": aid, "action": action, "request_id": request_id,
                               "recorded_at": now(), "detail": detail})
    return aid
