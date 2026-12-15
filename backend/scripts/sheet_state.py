"""Copy HUNT's data between a MongoDB and the Google Sheet used by scheduled cloud runs.

One-time move of the laptop's existing data into the Sheet (backend stopped, from backend/):

    python scripts/cloud_state.py push --email you@example.com   # persona graph + ledger into the database
    python scripts/sheet_state.py export                          # every collection into the Sheet

`import` does the reverse (Sheet -> the database in MONGODB_URI; existing collections are replaced).
Needs MONGODB_URI, HUNT_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["export", "import"])
    args = parser.parse_args()

    from hunt import sheet_state
    from hunt.config import get_settings
    from hunt.db import close_db, get_client

    settings = get_settings()
    db = get_client()[settings.mongodb_db_name]
    client = sheet_state.GoogleSheetClient.from_env()
    try:
        if args.action == "export":
            counts = await sheet_state.save_from_db(db, client)
        else:
            counts = await sheet_state.load_into_db(db, client)
        print(json.dumps(counts, indent=2))
        return 0
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
