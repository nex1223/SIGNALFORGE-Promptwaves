"""Print column names and checksums for explicitly selected research files."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def inspect(path):
    with path.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    with path.open(encoding="utf-8-sig", newline="") as source:
        if path.suffix == ".csv":
            columns = next(csv.reader(source, strict=True))
        elif path.suffix == ".jsonl":
            columns = list(json.loads(next(line for line in source if line.strip())).keys())
        else:
            raise ValueError("Expected .csv or .jsonl research input.")
    return {"file": path.name, "sha256": checksum, "columns": columns}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        print(json.dumps([inspect(p) for p in args.files], indent=2))
    except (OSError, ValueError, AttributeError, StopIteration, csv.Error):
        parser.exit(2, "Could not inspect a selected file. Check its path, type and header.\n")


if __name__ == "__main__":
    main()
