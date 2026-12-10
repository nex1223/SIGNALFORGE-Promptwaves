import csv
import hashlib
import io
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path

from .integrity import assess
from .models import Evidence, Manifest
from .store import Problem, append, audit, digest, latest, put_document

MAX_FILE = 64 * 1024 * 1024


def clock_value(value, clock):
    if clock == "ordinal":
        if isinstance(value, bool) or not re.fullmatch(r"-?[0-9]{1,15}", str(value)):
            raise ValueError("Invalid ordinal.")
        return int(value)
    s = str(value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        s += "T00:00:00+00:00"
    stamp = datetime.fromisoformat(s)
    if stamp.tzinfo is None:
        raise ValueError("Timestamp needs a time zone.")
    return stamp.astimezone(UTC).isoformat()


def read_bytes(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Missing, oversized or linked input.")
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized input.")
    return data


def unique_dict(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field.")
    return result


def rows(payload, filename):
    stream = io.StringIO(payload.decode("utf-8-sig"), newline="")
    if filename.endswith(".csv"):
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not all(fields):
            raise ValueError("Invalid CSV header.")
        for index, row in enumerate(reader, 1):
            if None in row or None in row.values():
                raise ValueError("Malformed CSV record.")
            yield index, row
    else:
        for index, line in enumerate(stream, 1):
            if not line.strip():
                continue  # blank lines, such as a trailing one, carry no record; numbering still follows the file
            row = json.loads(line, object_pairs_hook=unique_dict)
            if not isinstance(row, dict):
                raise ValueError("Expected a JSON object on each line.")
            yield index, row


def label(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("Invalid label.")
    value = str(value)
    value.encode("utf-8")
    if not value.strip() or len(value) > 180 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid label.")
    return value


def ingest(db, folder: Path, request_id):
    current = latest(db, "manifest")
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        raise Problem(409, "Provide the official research files and a local manifest.json first.")
    locator = "manifest.json"
    try:
        manifest = Manifest.model_validate(json.loads(read_bytes(manifest_path, 128_000),
                                                      object_pairs_hook=unique_dict))
        cutoff = clock_value(manifest.cutoff, manifest.clock)
        fingerprint = digest(manifest.model_dump())
        if current:
            if current["manifest_hash"] != fingerprint:
                raise Problem(409, "This ledger already holds a different dataset manifest.")
            for spec in manifest.files:
                locator = spec.file
                if hashlib.sha256(read_bytes(folder / spec.file, MAX_FILE)).hexdigest() != spec.sha256:
                    raise ValueError("Source checksum mismatch.")
            return current
        stats, seen, records_seen = [], {}, set()
        for spec in manifest.files:
            locator = spec.file
            path = folder / spec.file
            payload = read_bytes(path, MAX_FILE)
            if hashlib.sha256(payload).hexdigest() != spec.sha256:
                raise ValueError("Source checksum mismatch.")
            columns = spec.columns
            keys = set(columns.model_dump(exclude_none=True).values())
            count = admitted = future = duplicates = 0
            schema = None
            for index, row in rows(payload, spec.file):
                count += 1
                locator = f"{spec.file}, record {index}"
                if not keys.issubset(row):
                    raise ValueError("A mapped column is absent.")
                if schema is None:
                    schema = sorted(row)
                if set(row) != set(schema):
                    raise ValueError("Inconsistent columns.")
                event = clock_value(row[columns.time], manifest.clock)
                available = clock_value(row[columns.available], manifest.clock) if columns.available else event
                if max(event, available) > cutoff and spec.admission != "judge_reference":
                    future += 1
                    continue
                entity = label(row[columns.entity])
                sid = label(row[columns.source_id]) if columns.source_id else f"record-{index}"
                sector = label(row[columns.sector]) if columns.sector and row[columns.sector] else None
                close = None
                if columns.close:
                    if isinstance(row[columns.close], bool):
                        raise ValueError("Invalid closing price.")
                    close = float(row[columns.close])
                    if not math.isfinite(close) or not (1e-12 <= close <= 1e15):
                        raise ValueError("Invalid closing price.")
                col = columns.passage or columns.close
                passage = row[col]
                if not columns.passage and isinstance(passage, (int, float)):
                    passage = str(passage)
                if not isinstance(passage, str) or not passage.strip() or len(passage) > 12000:
                    raise ValueError("Invalid source passage.")
                passage.encode("utf-8")
                origin = "reference" if spec.admission == "judge_reference" else "dataset"
                identity = (spec.file, entity, sid)
                row_hash = digest(row)
                if identity in seen and seen[identity] != row_hash:
                    raise ValueError("A source identifier describes different records.")
                seen[identity] = row_hash
                repeated = (origin, spec.admission, entity, spec.source_type, event, available,
                            passage, close, sector, sid if columns.source_id else None)
                if repeated in records_seen:
                    duplicates += 1
                    continue
                records_seen.add(repeated)
                state, reasons = assess(passage, spec.admission != "secondary")
                did = "doc_" + digest(identity)[:32]
                doc = Evidence(evidence_id="ev_" + digest([did, col, row_hash])[:32], document_id=did,
                               source_id=sid, entity_code=entity, source_type=spec.source_type,
                               passage=passage, content_hash=row_hash, event_time=event,
                               available_time=available, trust_status=state, reasons=reasons,
                               file_name=spec.file, record_locator=f"record {index}, column {col}",
                               sector=sector, close=close,
                               close_locator=f"record {index}, column {columns.close}" if columns.close else None)
                put_document(db, doc, row, origin)
                admitted += 1
            if not count:
                raise ValueError("Source file is empty.")
            stats.append({"file": spec.file, "sha256": spec.sha256, "columns": schema,
                          "mapping": columns.model_dump(exclude_none=True), "admission": spec.admission,
                          "source_type": spec.source_type, "rows": count, "stored": admitted,
                          "after_cutoff": future, "duplicates": duplicates})
    except (ValueError, KeyError, TypeError, OverflowError, OSError, csv.Error) as exc:
        reason = str(exc) if type(exc) is ValueError else ""
        # Avoid returning raw field values, local paths or validation payloads.
        safe = {"Source checksum mismatch.", "A mapped column is absent.", "A source identifier describes different records."}
        detail = reason if reason in safe else "Check schema, values and file mapping."
        raise Problem(422, f"Dataset import failed at {locator}. {detail}") from exc
    entities = [row[0] for row in db.execute("SELECT DISTINCT entity FROM documents WHERE origin='dataset' ORDER BY entity")]
    if not entities:
        raise Problem(422, "The import contains no historical records at or before the cutoff.")
    result = {"status": "ready", "dataset_id": manifest.dataset_id, "cutoff": cutoff, "clock": manifest.clock,
              "cutoff_source": manifest.cutoff_source, "target": manifest.target.model_dump() if manifest.target else None,
              "manifest_hash": fingerprint, "parser_version": 1, "files": stats, "entities": entities,
              "audit_id": audit(db, "dataset.ingest", request_id)}
    return append(db, "manifest", fingerprint, result)
