from collections import defaultdict
from math import isclose

from .models import DISCLOSURE, Limits
from .research import price_series
from .store import Problem, append, audit, evidence, latest, now, uid


def stress(weights, histories):
    if not weights:
        return {"max_drawdown": 0.0, "observations": 0, "worst_period_return": None, "scenario": "Cash only"}
    dates = sorted(histories[next(iter(weights))])
    if len(dates) < 2 or any(set(histories[e]) != set(dates) for e in weights):
        return {"max_drawdown": None, "observations": 0, "worst_period_return": None,
                "scenario": "Price histories lack a complete common calendar."}
    cash = 1 - sum(weights.values())
    peak = previous = 1.0
    drawdown = 0.0
    worst = None
    for index, t in enumerate(dates):
        nav = cash + sum(w * histories[e][t].close / histories[e][dates[0]].close for e, w in weights.items())
        peak = max(peak, nav)
        drawdown = max(drawdown, 1 - nav / peak)
        if index:
            change = nav / previous - 1
            worst = min(worst, change) if worst is not None else change
        previous = nav
    return {"max_drawdown": round(drawdown, 10), "observations": len(dates),
            "worst_period_return": worst, "scenario": "Buy and hold over admitted closes; cash earns zero."}


def rebalance(db, limits: Limits, request_id):
    manifest = latest(db, "manifest")
    if not manifest:
        raise Problem(409, "Ingest the official dataset before rebalancing.")
    candidates, histories, excluded = [], {}, {}
    previous = latest(db, "portfolio")
    for entity in manifest["entities"]:
        if latest(db, "resolution", entity):
            excluded[entity] = "The target outcome has already been released."
            continue
        research = latest(db, "run_live", entity)
        if not research or not research["forecast"] or research["forecast"]["probability"] <= 0.5:
            excluded[entity] = "No current favorable forecast."
            continue
        if research["metrics"]["contradicted"] or research["price_conflict"]:
            excluded[entity] = "Conflicting primary evidence."
            continue
        docs = evidence(db, entity, "live")
        sectors = {d.sector for d in docs if d.sector and d.trust_status == "admissible"}
        prices, conflict = price_series(docs)
        if len(sectors) != 1 or len(prices) < 2 or conflict:
            excluded[entity] = "A consistent sector and at least two admitted closes are required."
            continue
        histories[entity] = prices
        candidates.append((-research["forecast"]["probability"], entity, sectors.pop()))
    weights, sectors, positions, sector_totals = {}, {}, [], defaultdict(float)
    for score, entity, sector in sorted(candidates):
        weight = round(min(limits.position, limits.sector - sector_totals[sector], limits.gross - sum(weights.values())), 10)
        if weight <= 0:
            excluded[entity] = "Position, sector or total invested limit reached."
            continue
        weights[entity] = weight
        sectors[entity] = sector
        sector_totals[sector] += weight
    attempted = stress(weights, histories)
    violations = []
    if attempted["max_drawdown"] is None:
        violations.append("stress_history_unavailable")
    elif attempted["max_drawdown"] > limits.max_drawdown:
        violations.append("historical_drawdown_limit")
    if violations:
        for entity in weights:
            excluded[entity] = "Proposed portfolio failed the historical stress check."
        weights.clear()
        sector_totals.clear()
    for entity, weight in weights.items():
        positions.append({"entity_code": entity, "sector": sectors[entity], "weight": weight})
    cash = round(1 - sum(weights.values()), 10)
    if (cash < -1e-9 or sum(weights.values()) > limits.gross + 1e-9
            or any(w > limits.position + 1e-9 for w in weights.values())
            or any(w > limits.sector + 1e-9 for w in sector_totals.values())
            or not isclose(cash + sum(weights.values()), 1, abs_tol=1e-9)):
        raise Problem(409, "Allocation failed a hard constraint.")
    prior = {p["entity_code"]: p["weight"] for p in previous["positions"]} if previous else {}
    old_cash = previous["cash"] if previous else 1
    turnover = (abs(cash - old_cash) + sum(abs(weights.get(e, 0) - prior.get(e, 0))
                                          for e in set(weights) | set(prior))) / 2
    pid = uid("paper")
    return append(db, "portfolio", pid, {
        "portfolio_id": pid, "previous_id": previous["portfolio_id"] if previous else None,
        "paper_only": True, "positions": positions, "sector_weights": dict(sector_totals),
        "cash": cash, "limits": limits.model_dump(), "turnover": round(turnover, 10),
        "concentration_hhi": sum(w * w for w in weights.values()), "excluded": excluded,
        "stress": stress(weights, histories) if violations else attempted, "proposed_stress": attempted,
        "rejected_constraints": violations, "created_at": now(), "audit_id": audit(db, "portfolio.rebalance", request_id),
        "disclosure": DISCLOSURE})
