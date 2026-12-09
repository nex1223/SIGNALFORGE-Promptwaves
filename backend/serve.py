"""Launch the local judging desk or an isolated synthetic demo."""
import argparse
import os
from getpass import getpass
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from app.main import create_app
from app.ingest import ingest
from app.models import Limits
from app.portfolio import rebalance
from app.research import run
from app.store import initialize, transaction


MIN_KEY_LENGTH = 16


def check_key(key):
    """Refuse keys short enough to guess. The server also pauses key checks after repeated failures."""
    key = (key or "").strip()
    if len(key) < MIN_KEY_LENGTH:
        raise SystemExit(f"The desk key needs at least {MIN_KEY_LENGTH} characters. Generate one with:\n"
                         "  python3 -c \"import secrets; print(secrets.token_urlsafe(18))\"")
    return key


def demo_app(folder, key):
    from tests.fixtures import write_fixture

    data, *_ = write_fixture(folder)
    db_path = folder / "demo.sqlite3"
    limits = Limits()
    initialize(db_path)
    with transaction(db_path, write=True) as db:
        manifest = ingest(db, data, "demo-start")
        for entity in manifest["entities"]:
            run(db, entity, "live", "demo-start")
        rebalance(db, limits, "demo-start")
    return create_app(db_path, data, key=key, limits=limits)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use a temporary desk seeded with synthetic research.")
    args = parser.parse_args()
    key = check_key(os.environ.get("SIGNALFORGE_DESK_KEY")
                    or getpass(f"Choose the private desk key for this server session ({MIN_KEY_LENGTH}+ characters): "))
    if args.demo:
        with TemporaryDirectory(prefix="signalforge-demo-") as temp:
            uvicorn.run(demo_app(Path(temp), key), host="127.0.0.1", port=8000, access_log=False)
    else:
        uvicorn.run(create_app(key=key), host="127.0.0.1", port=8000, access_log=False)
