from collections import Counter, defaultdict, deque

from .integrity import conflicting_claims, coordination, sentences, signal, verify
from .models import DISCLOSURE, MODEL, POLICY, Evidence, Forecast, Judge, Perspective, Proposal
from .store import Problem, append, audit, digest, evidence, get, latest, now, uid

ANALYST_LIMIT = 96
PASSAGES_PER_SOURCE = 4


def price_series(docs):
    observations = defaultdict(list)
    for doc in docs:
        if doc.trust_status == "admissible" and doc.close is not None and doc.event_time is not None:
            observations[doc.event_time].append(doc)
    if any(len({d.close for d in group}) != 1 for group in observations.values()):
        return {}, True
    return {t: observations[t][0] for t in sorted(observations)}, False


def select_sources(docs):
    # Keep each source pending or admitted on its own merits. Reserve room for both.
    ordered = sorted(docs, key=lambda d: (d.file_name == "judge-feed", d.event_time is not None,
                                          d.event_time if d.event_time is not None else 0, d.evidence_id),
                     reverse=True)
    selected = []
    for admissible in (True, False):
        groups = defaultdict(deque)
        for doc in ordered:
            if (doc.trust_status == "admissible") == admissible:
                groups[doc.source_type].append(doc)
        queue = deque(groups.values())
        for _ in range(ANALYST_LIMIT):
            if not queue:
                break
            group = queue.popleft()
            selected.append(group.popleft())
            if group:
                queue.append(group)
    return selected


def analyst(role, docs):
    direction = {"Bull": 1, "Bear": -1, "Forensic": 0}[role]
    proposals, flagged = [], []
    for doc in docs:
        if role == "Forensic" and doc.trust_status != "admissible":
            flagged.append(doc.evidence_id)
        for start, end, quote in list(sentences(doc))[:PASSAGES_PER_SOURCE]:
            topic, polarity = signal(quote)
            if polarity == direction:
                proposals.append(Proposal(claim=quote, evidence_ids=[doc.evidence_id], start=start, end=end,
                                          issue=topic, polarity=polarity))
    if role == "Forensic":
        repeated = coordination(docs)
        findings = [f"{len(flagged)} source(s) require review.",
                    f"{len(repeated)} flagged source(s) share a five-word phrase."]
        flagged = sorted(set(flagged + repeated))
        invalidation = "An independent primary passage can resolve a disputed statement."
    else:
        findings = [f"{len(proposals)} candidate passages with a {role.lower()} reading."]
        invalidation = "A contrary primary observation on the same indicator can weaken this thesis."
    return Perspective(role=role, proposals=proposals, flagged_evidence=flagged,
                       findings=findings, invalidation=invalidation)


def judge(claims, by_id, prices, price_conflict):
    # Use the latest uncontested observation per indicator. Repetition never adds votes.
    by_issue = defaultdict(list)
    for claim in claims:
        if claim.support_status == "supported" and claim.polarity:
            by_issue[claim.issue].append(claim)
    selected = []
    for group in by_issue.values():
        latest_time = max(by_id[c.evidence_ids[0]].event_time for c in group)
        selected.append(min((c for c in group if by_id[c.evidence_ids[0]].event_time == latest_time),
                            key=lambda c: c.claim_id))
    signs = [c.polarity for c in selected]
    price_basis = []
    if len(prices) >= 2:
        earlier, recent = list(prices.values())[-2:]
        signs.append((recent.close > earlier.close) - (recent.close < earlier.close))
        price_basis = [earlier.evidence_id, recent.evidence_id]
    disputed = any(c.support_status == "contradicted" for c in claims) or price_conflict
    score = sum(signs) / (len(signs) + 2) if signs and not disputed else 0
    direction = "favorable" if score > 0 else "unfavorable" if score < 0 else "abstain"
    rationale = ("Primary sources conflict. The tribunal abstained." if disputed else
                 "The available observations give no directional advantage." if not score else
                 "The most recent verified indicators and available price movement lean " + direction + ".")
    return Judge(decision=direction, rationale=rationale, score=score,
                 supporting_claims=[c.claim_id for c in selected if c.polarity * score > 0],
                 dissenting_claims=[c.claim_id for c in claims if c.support_status == "contradicted" or
                                    (c.support_status == "supported" and c.polarity * score < 0)]), price_basis


def run(db, entity, view, request_id):
    manifest = latest(db, "manifest")
    if not manifest:
        raise Problem(409, "Ingest the official dataset before running research.")
    if entity not in manifest["entities"]:
        raise Problem(404, "Entity is absent from the admitted dataset.")
    docs = evidence(db, entity, view)
    snapshot = "snap_" + digest([manifest["manifest_hash"], [d.evidence_id for d in docs]])[:32]
    previous = latest(db, "run_" + view, entity)
    released = latest(db, "resolution", entity)
    closed = released is not None
    if previous and previous["evidence_snapshot_id"] == snapshot and previous.get("forecasting_closed", False) == closed:
        return previous
    selected = select_sources(docs)
    by_id = {d.evidence_id: d for d in selected}
    roles = [analyst(role, selected) for role in ("Bull", "Bear", "Forensic")]
    claims = [verify(p, by_id) for role in roles for p in role.proposals]
    conflicting_claims(claims, by_id)
    prices, price_conflict = price_series(docs)
    decision, price_basis = judge(claims, by_id, prices, price_conflict)
    checked = [c for c in claims if c.support_status == "supported"]
    counts = Counter(c.support_status for c in claims)
    # Reuse an existing probability only if its decision-making evidence is identical.
    basis = digest([manifest["target"], sorted((c.claim_id, c.support_status) for c in claims
                   if c.polarity and c.support_status != "insufficient"), decision.score, price_basis])
    forecast = None
    prior = latest(db, "forecast_" + view, entity)
    if manifest["target"] and decision.score and not released:
        if previous and previous["forecast_basis"] == basis and previous["forecast"]:
            forecast = previous["forecast"]
        else:
            forecast = Forecast(forecast_id=uid("fc"), prior_forecast_id=prior["forecast_id"] if prior else None,
                                entity_code=entity, view=view, target=manifest["target"],
                                probability=round(0.5 + 0.35 * decision.score, 2),
                                direction=decision.decision, evidence_snapshot_id=snapshot,
                                created_at=now()).model_dump()
            append(db, "forecast_" + view, forecast["forecast_id"], forecast, entity)
    aid = audit(db, "research." + view, request_id)
    run_id = uid("run")
    verified = []
    for claim in claims:
        item = claim.model_dump()
        item["claim_id"] = "cl_" + digest([run_id, item["claim_id"]])[:32]
        verified.append(item)
    ids = {c.claim_id: item["claim_id"] for c, item in zip(claims, verified, strict=True)}
    ruling = decision.model_dump()
    for field in ("supporting_claims", "dissenting_claims"):
        ruling[field] = [ids[i] for i in ruling[field]]
    for item in verified:
        cited = item["evidence_ids"] + item["conflicting_evidence"]
        append(db, "claim", item["claim_id"], {"claim": item, "run_id": run_id, "evidence_ids": cited})
    missing = []
    if released:
        missing.append("An outcome has already been released. New forecasts are closed for this entity.")
    if not manifest["target"]:
        missing.append("The operator has yet to map the official binary target and horizon.")
    if len(prices) < 2:
        missing.append("Fewer than two consistent primary closing prices are available.")
    if not checked:
        missing.append("No proposed fact passed citation verification.")
    simple = {"finding": decision.rationale, "why_it_matters": "Only verified indicators can influence the estimate.",
              "risk": "New or conflicting evidence can change this result.", "missing": missing,
              "confidence": f"Estimated probability for the defined outcome: {forecast['probability']:.0%}."
                            if forecast else "No defensible probability was issued.",
              "change": "First analysis of this evidence." if not previous else
                        ("The evidence supporting the estimate changed." if basis != previous["forecast_basis"]
                         else "The new material did not change the evidence supporting the estimate.")}
    report = {"run_id": run_id, "status": "completed", "entity_code": entity, "view": view, "cutoff": manifest["cutoff"],
              "evidence_snapshot_id": snapshot, "evidence_ids": [d.evidence_id for d in docs],
              "analyzed_evidence_ids": list(by_id), "agents": [a.model_dump() for a in roles], "judge": ruling,
              "claims": verified, "price_evidence_ids": price_basis, "price_conflict": price_conflict,
              "integrity": dict(Counter(d.trust_status for d in docs)),
              "metrics": {"factual_claims": len(claims), "supported": len(checked),
                          "rejected": len(claims) - len(checked), "contradicted": counts["contradicted"],
                          "citation_coverage": len(checked) / len(claims) if claims else None,
                          "model_calls": 0, "model_cost": 0},
              "simple": simple, "forecast": forecast, "forecast_basis": basis, "forecasting_closed": closed,
              "model_version": MODEL, "prompt_version": POLICY, "created_at": now(),
              "audit_id": aid, "disclosure": DISCLOSURE}
    return append(db, "run_" + view, run_id, report, entity)


def lookup(db, kinds, identifier):
    for kind in kinds:
        try:
            return get(db, kind, identifier)
        except Problem as exc:
            if exc.status != 404:
                raise
    raise Problem(404, "No such record.")


def citations(db, claim_id):
    receipt = get(db, "claim", claim_id)
    passages = []
    for eid in dict.fromkeys(receipt["evidence_ids"]):
        row = db.execute("SELECT body FROM documents WHERE id=? AND origin!='reference'", (eid,)).fetchone()
        passages.append(Evidence.model_validate_json(row[0]).model_dump())
    return {**receipt, "passages": passages}
