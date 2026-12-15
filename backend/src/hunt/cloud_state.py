"""Carry the files HUNT keeps on local disk into an ephemeral cloud session, through MongoDB.

A scheduled cloud run starts on an empty machine. Everything in Mongo (jobs, applications, rate limits,
daily runs) is already shared, but two things live only on the laptop's disk and are gitignored:

  * the persona graph (Kuzu, `data/persona/<user_id>.db`), which tailoring and screening answers read;
  * the outreach ledger (`data/outreach/ledger.csv`), which stops re-applying to jobs applied to by hand.

`push` (run on the laptop, backend stopped) snapshots both into the `cloud_state` collection.
`restore` (run at the start of every cloud cycle) writes them back to disk on the cloud machine.
The snapshot never goes through git.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

COLLECTION = "cloud_state"


def _collection():
    from hunt.config import get_settings
    from hunt.db import get_client
    return get_client()[get_settings().mongodb_db_name][COLLECTION]


def _ledger_path() -> Path:
    from hunt.config import get_settings
    from hunt.submit.safety.blacklist import default_ledger_path
    configured = get_settings().outreach_ledger_path
    return Path(configured) if configured else default_ledger_path()


async def push(user_id: str) -> dict:
    """Snapshot the local persona graph and ledger into Mongo. Returns counts for the operator."""
    from hunt.persona.repo import PersonaRepo
    repo = PersonaRepo(user_id)
    persona = repo.fetch()
    career = repo.fetch_career()
    people = repo.fetch_people()
    ledger = _ledger_path()
    ledger_csv = ledger.read_text(encoding="utf-8") if ledger.is_file() else None
    await _collection().replace_one(
        {"_id": user_id},
        {
            "_id": user_id,
            "persona": persona.model_dump(mode="json"),
            "career": career.model_dump(mode="json"),
            "people": people.model_dump(mode="json"),
            "ledger_csv": ledger_csv,
            "pushed_at": datetime.now(timezone.utc),
        },
        upsert=True,
    )
    return {
        "skills": len(persona.skills),
        "experiences": len(persona.experiences),
        "projects": len(persona.projects),
        "ledger_rows": max(0, len((ledger_csv or "").strip().splitlines()) - 1),
    }


async def restore(user_id: str) -> dict:
    """Write the Mongo snapshot back to local disk. A missing snapshot is reported, not an error."""
    from hunt.persona.models import CareerIn, PeopleIn, PersonaIn
    from hunt.persona.repo import PersonaRepo
    snapshot = await _collection().find_one({"_id": user_id})
    if snapshot is None:
        return {"restored": False, "reason": "no_snapshot"}
    repo = PersonaRepo(user_id)
    if not repo.fetch().skills:   # empty graph on a fresh machine; never overwrite a populated one
        repo.upsert(PersonaIn.model_validate(snapshot["persona"]))
        if snapshot.get("career"):
            repo.replace_career(CareerIn.model_validate(snapshot["career"]))
        if snapshot.get("people"):
            repo.upsert_people(PeopleIn.model_validate(snapshot["people"]))
    ledger = _ledger_path()
    if snapshot.get("ledger_csv") and not ledger.is_file():
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(snapshot["ledger_csv"], encoding="utf-8")
    return {"restored": True, "pushed_at": str(snapshot.get("pushed_at"))}
