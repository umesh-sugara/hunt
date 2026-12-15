"""Copy the laptop-only persona graph and outreach ledger into MongoDB for scheduled cloud runs.

Stop the backend first (Kuzu allows one writer), then from backend/:

    python scripts/cloud_state.py push --email you@example.com

Run it again whenever the persona or ledger changes on the laptop.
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
    parser.add_argument("action", choices=["push", "restore"])
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    from hunt import cloud_state
    from hunt.auth.models import User
    from hunt.db import close_db, init_db
    from hunt.main import document_models

    await init_db(document_models())
    try:
        user = await User.find_one(User.email == args.email.lower())
        if user is None:
            print(f"No HUNT user with email {args.email}", file=sys.stderr)
            return 2
        result = await getattr(cloud_state, args.action)(str(user.id))
        print(json.dumps(result, indent=2, default=str))
        return 0
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
