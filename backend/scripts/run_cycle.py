"""Run exactly one HUNT cycle and exit: built for a scheduled, ephemeral cloud session.

The always-on worker (DAILY_WORKER_ENABLED in the API process) needs a machine that stays up. This runs the
same cycle once (scheduler.execute_daily_run) so a scheduled job can start a fresh machine, run, and stop.

What the cycle does is decided by the environment, exactly as for the worker:

* default, SUBMIT_MODE=form_fill_only: discover new jobs and prepare review packets for shortlisted ones.
  No employer form is opened and nothing is submitted.
* SUBMIT_MODE=auto_submit: shortlist the best new jobs and submit them within the per-platform daily caps
  (hosted ATS also needs ATS_AUTO_SUBMIT=true), then discover more. Real applications go out.

The STOP file and the per-user kill switch still halt submission. SUBMIT_DISABLED_PLATFORMS switches
platforms off (the cloud default below leaves only hosted ATS boards: no personal login is needed there).

    cd backend && python scripts/run_cycle.py --email you@example.com

Prints the cycle summary as JSON. Exit 0 = cycle finished; 1 = interrupted; 2 = setup problem.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# The cycle's ownership guard requires the worker switch; continuous mode gives one cycle key per minute.
os.environ["DAILY_WORKER_ENABLED"] = "true"
os.environ["DAILY_CONTINUOUS"] = "true"
os.environ.setdefault("DAILY_DISCOVERY_MINUTES", "0")
os.environ.setdefault("SUBMIT_DISABLED_PLATFORMS", "naukri,foundit,linkedin,indeed,wellfound")


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", default=os.environ.get("HUNT_USER_EMAIL"),
                        help="HUNT account to run for (or HUNT_USER_EMAIL)")
    parser.add_argument("--sheet", action="store_true", default=bool(os.environ.get("HUNT_SHEET_ID")),
                        help="load the data from the Google Sheet first and save it back after (default when "
                             "HUNT_SHEET_ID is set); the database is then only a temporary engine")
    args = parser.parse_args()
    if not args.email:
        print("Give --email or set HUNT_USER_EMAIL", file=sys.stderr)
        return 2

    from hunt import sheet_state
    from hunt.config import get_settings
    from hunt.db import close_db, get_client, init_db
    from hunt.logging import configure_logging
    from hunt.main import document_models

    configure_logging()
    settings = get_settings()
    if not settings.mongodb_uri:
        print("MONGODB_URI is not set", file=sys.stderr)
        return 2
    sheet = None
    loaded = None
    if args.sheet:
        sheet = sheet_state.GoogleSheetClient.from_env()
        loaded = await sheet_state.load_into_db(get_client()[settings.mongodb_db_name], sheet)
    await init_db(document_models())
    try:
        return await _cycle(args, settings, loaded)
    finally:
        if sheet is not None and loaded is not None:   # never overwrite the Sheet after a failed load
            saved = await sheet_state.save_from_db(get_client()[settings.mongodb_db_name], sheet)
            print(json.dumps({"sheet_saved": saved}), flush=True)
        await close_db()


async def _cycle(args, settings, loaded) -> int:
    from hunt import cloud_state
    from hunt.auth.models import User
    from hunt.submit.models import DailyRun
    from hunt.submit.platforms._shared import current_submit_mode
    from hunt.submit.safety.blacklist import seed_global_blacklist
    from hunt.submit.safety.kill_switch import is_killed
    from hunt.submit.safety.scheduler import (
        _IST_TZ, claim_daily_run, cycle_key, execute_daily_run, retire_expired_runs,
    )
    await seed_global_blacklist()
    user = await User.find_one(User.email == args.email.lower())
    if user is None:
        print(f"No HUNT user with email {args.email}", file=sys.stderr)
        return 2
    if not user.settings.daily_enabled:
        print("The daily run is off for this user: turn it on in the app (Submit -> schedule)", file=sys.stderr)
        return 2
    user_id = str(user.id)
    restored = await cloud_state.restore(user_id)
    killed, kill_reason = await is_killed(user_id)

    now = datetime.now(timezone.utc)
    await retire_expired_runs(user_id, now=now)
    run = await claim_daily_run(user_id, cycle_key(now.astimezone(_IST_TZ), True), user.settings.daily_revision)
    if run is None:
        print("Another cycle holds this minute's slot; try again later", file=sys.stderr)
        return 1
    await execute_daily_run(user, run)
    finished = await DailyRun.get(run.id)
    report = {
        "mode": current_submit_mode().value,
        "ats_auto_submit": settings.ats_auto_submit,
        "disabled_platforms": settings.submit_disabled_platforms,
        "kill_switch": kill_reason if killed else None,
        "sheet_loaded": loaded,
        "state_restore": restored,
        "state": finished.state if finished else "unknown",
        "error": finished.error if finished else None,
        "summary": finished.summary if finished else {},
    }
    print(json.dumps(report, indent=2, default=str))
    return 0 if finished and finished.state.startswith("completed") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
