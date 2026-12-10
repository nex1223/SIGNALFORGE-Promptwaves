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
    # Browsers send the key in an HTTP header, which cannot carry spaces at its ends or non-ASCII text.
    if not all("!" <= c <= "~" for c in key):
        raise SystemExit("The desk key must use printable ASCII characters without spaces.")
    return key


def port(value):
    number = int(value) if value.isascii() and value.isdecimal() and len(value) <= 5 else 0
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("choose a port from 1 to 65535")
    return number


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use a temporary desk seeded with synthetic research.")
    parser.add_argument("--port", type=port, default=8000, help="Port on 127.0.0.1 to listen on (default 8000).")
    return parser.parse_args(argv)


def demo_app(folder, key):
    # Imported here so the real desk never loads test fixtures.
    from tests.fixtures import write_fixture  # noqa: PLC0415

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


def serve(app, listen_port):
    # Loopback only. Expose the desk through a tunnel instead (see SECURITY.md).
    uvicorn.run(app, host="127.0.0.1", port=listen_port, access_log=False, server_header=False)


if __name__ == "__main__":
    args = options()
    key = check_key(os.environ.get("SIGNALFORGE_DESK_KEY")
                    or getpass(f"Choose the private desk key for this server session ({MIN_KEY_LENGTH}+ characters): "))
    if args.demo:
        with TemporaryDirectory(prefix="signalforge-demo-") as temp:
            serve(demo_app(Path(temp), key), args.port)
    else:
        serve(create_app(key=key), args.port)
