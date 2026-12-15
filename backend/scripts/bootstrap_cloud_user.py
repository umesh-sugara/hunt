"""Start a fresh cloud data set from the resume in the repo: no laptop data, no LLM call.

Creates the HUNT user (daily run on, hosted ATS sources) with the persona built from data/resume/master.yaml,
and writes the compact state file a Claude session copies into the Google Sheet with its connector.
`run_cycle.py --bootstrap` does the same automatically when the Sheet has no user yet.

    python scripts/bootstrap_cloud_user.py --email you@example.com --state-file /tmp/hunt-state.json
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
    parser.add_argument("--email", required=True)
    parser.add_argument("--state-file", required=True)
    parser.add_argument("--prepare-limit", type=int, default=10)
    args = parser.parse_args()

    from hunt import cloud_state, sheet_state
    from hunt.auth.models import User
    from hunt.config import get_settings
    from hunt.db import close_db, get_client, init_db
    from hunt.main import document_models

    await init_db(document_models())
    try:
        if await User.find_one(User.email == args.email.lower()):
            print("That user already exists in this database", file=sys.stderr)
            return 2
        user_id = await cloud_state.bootstrap_user(args.email, prepare_limit=args.prepare_limit)
        db = get_client()[get_settings().mongodb_db_name]
        saved = await sheet_state.save_from_db(db, sheet_state.FileSheetClient(args.state_file), compact=True)
        print(json.dumps({"user": user_id, "tabs": saved}, indent=2))
        return 0
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
