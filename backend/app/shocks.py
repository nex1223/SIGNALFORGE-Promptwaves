import json
import time

from .integrity import assess, related_sources
from .models import DISCLOSURE, Evidence
from .portfolio import rebalance
from .research import run
from .store import Problem, append, audit, digest, evidence, latest, put_document


def shock(db, item, limits, request_id):
    started = time.perf_counter()
    identifier = "shock_" + digest(item.event_id)[:32]
    body_hash = digest(item.model_dump())
    existing = db.execute("SELECT body FROM ledger WHERE id=?", (identifier,)).fetchone()
    if existing:
        old = json.loads(existing[0])
        if old["input_hash"] != body_hash:
            raise Problem(409, "The event ID already identifies different content.")
        return old
    manifest = latest(db, "manifest")
    if not manifest:
        raise Problem(409, "Ingest the official dataset before adding feed items.")
    if item.entity_code not in manifest["entities"]:
        raise Problem(404, "Unknown entity.")
    matches = {}
    if item.reference_id:
        rows = db.execute("""SELECT body FROM documents WHERE origin='reference'
                             AND json_extract(body,'$.source_id')=?""", (item.reference_id,))
        for row in rows:
            doc = Evidence.model_validate_json(row[0])
            if doc.passage == item.passage and doc.entity_code in manifest["entities"]:
                if doc.entity_code in matches:
                    raise Problem(409, "Reference ID is ambiguous for this entity.")
                matches[doc.entity_code] = doc
        if item.entity_code not in matches:
            matches.clear()
    entities = sorted(matches) if matches else [item.entity_code]
    corroboration = {e: related_sources(item.passage, evidence(db, e, "live")) for e in entities}
    before = {e: run(db, e, "live", request_id) for e in entities}
    previous = latest(db, "portfolio") or rebalance(db, limits, request_id)
    aid = audit(db, "shocks.reanalyze", request_id)
    state, reasons = assess(item.passage, bool(matches))
    if item.reference_id and not matches:
        reasons.append("Reference ID, entity and exact passage could not be verified together.")
    evidence_ids = []
    for entity in entities:
        ref = matches.get(entity)
        # Re-submitting a verified release under a different event ID cannot amplify it.
        eid = "ev_" + digest(["release", ref.evidence_id] if ref else ["feed", entity, item.passage])[:32]
        if not db.execute("SELECT 1 FROM documents WHERE id=?", (eid,)).fetchone():
            doc = Evidence(evidence_id=eid, document_id="doc_" + eid[3:], source_id=ref.source_id if ref else item.event_id,
                           entity_code=entity, source_type=ref.source_type if ref else "judge_feed",
                           passage=item.passage, content_hash=ref.content_hash if ref else digest(item.passage),
                           event_time=ref.event_time if ref else None, available_time=ref.available_time if ref else None,
                           trust_status=state, reasons=reasons, file_name=ref.file_name if ref else "judge-feed",
                           record_locator=ref.record_locator if ref else item.event_id,
                           sector=ref.sector if ref else None, close=ref.close if ref else None,
                           close_locator=ref.close_locator if ref else None)
            put_document(db, doc, item.model_dump(), "live")
        evidence_ids.append(eid)
    after = {e: run(db, e, "live", request_id) for e in entities}
    portfolio = rebalance(db, limits, request_id)
    def summary(report):
        return {key: report[key] for key in ("run_id", "evidence_snapshot_id", "judge", "simple", "forecast", "audit_id")}
    changes = {}
    for e in entities:
        a, b = before[e], after[e]
        delta = None
        if a["forecast"] and b["forecast"]:
            delta = round(b["forecast"]["probability"] - a["forecast"]["probability"], 4)
        changes[e] = {"before": summary(a), "after": summary(b), "probability_delta": delta,
                      "contradicting_evidence": sorted({eid for c in b["claims"] for eid in c["conflicting_evidence"]})}
    return append(db, "shock", identifier, {
        "shock_id": identifier, "event_id": item.event_id, "input_hash": body_hash, "integrity_status": state,
        "integrity_reasons": reasons, "related_primary_evidence": corroboration, "affected_entities": entities,
        "evidence_ids": evidence_ids, "changes": changes, "portfolio_before": previous, "portfolio_after": portfolio,
        "audit_id": aid, "latency_ms": round((time.perf_counter() - started) * 1000, 2), "disclosure": DISCLOSURE})
