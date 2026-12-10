"""Offline operator entry point for explicitly released binary outcomes."""
import argparse
import json
import sqlite3
from datetime import datetime, UTC
from pathlib import Path

from .research import lookup
from .store import Problem, append, transaction


def resolve(db, forecast_id, outcome, released_at, source):
    forecast = lookup(db, ("forecast_historical", "forecast_live"), forecast_id)
    released = datetime.fromisoformat(released_at)
    if (released.tzinfo is None or not isinstance(outcome, int) or isinstance(outcome, bool)
            or outcome not in (0, 1) or not source.strip() or len(source) > 180):
        raise ValueError("Supply a binary outcome, a timezone-aware release and an official source locator.")
    if not datetime.fromisoformat(forecast["created_at"]) < released <= datetime.now(UTC):
        raise ValueError("The release must follow the forecast and already be public.")
    result = {"forecast_id": forecast_id, "outcome": outcome, "released_at": released.isoformat(), "source": source,
              "brier": (forecast["probability"] - outcome) ** 2}
    old = db.execute("SELECT body FROM ledger WHERE kind='resolution' AND id=?", ("res_" + forecast_id,)).fetchone()
    if old:
        if json.loads(old[0]) != result:
            raise Problem(409, "This forecast already has a different resolution.")
        return result
    return append(db, "resolution", "res_" + forecast_id, result, forecast["entity_code"])


def scores(db):
    row = db.execute("SELECT COUNT(*), AVG(json_extract(body,'$.brier')) FROM ledger WHERE kind='resolution'").fetchone()
    return {"resolved": row[0], "brier_score": row[1]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("forecast_id")
    parser.add_argument("outcome", type=int, choices=(0, 1))
    parser.add_argument("released_at")
    parser.add_argument("source")
    args = parser.parse_args(argv)
    if not args.database.is_file():
        parser.error("Database does not exist.")
    try:
        with transaction(args.database, write=True) as conn:
            print(json.dumps(resolve(conn, args.forecast_id, args.outcome, args.released_at, args.source)))
    except Problem as exc:
        parser.exit(2, f"Resolution refused: {exc.message}\n")
    except ValueError as exc:
        parser.exit(2, f"Resolution refused: {exc}\n")
    except sqlite3.DatabaseError:
        parser.exit(2, "Resolution refused: the file is not a readable SignalForge ledger.\n")


if __name__ == "__main__":
    main()
