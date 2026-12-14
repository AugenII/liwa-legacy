"""Drain queued agent jobs. The web app also runs a new job before it responds."""

import datetime as dt
import json
import os
import sys
from pathlib import Path

from agents.orchestrator import process_queued
from app import DEFAULT_DB, connect, init_db


def main():
    path = Path(os.environ.get("DATABASE_PATH") or DEFAULT_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        init_db(conn)
        processed = process_queued(conn, dt.date.today())
    finally:
        conn.close()
    json.dump(
        {
            "processed": processed,
            "note": "New inquiries also run inside the web request. This command only drains leftovers.",
        },
        sys.stdout,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
