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

import re
from datetime import datetime, timezone
from pathlib import Path

COLLECTION = "cloud_state"
RESUME = Path(__file__).resolve().parents[3] / "data" / "resume" / "master.yaml"
_LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_TOP_COMMA = re.compile(r",(?![^()]*\))")   # a comma outside parentheses: "AWS (Bedrock, S3)" stays one skill


def _year(value) -> int | None:
    match = re.match(r"(\d{4})", str(value or ""))
    return int(match.group(1)) if match else None


def persona_from_resume(path: Path):
    """rendercv master.yaml -> PersonaIn, field by field."""
    import yaml
    from hunt.persona.models import EducationIn, ExperienceIn, PersonaIn, ProjectIn, SkillIn
    cv = yaml.safe_load(path.read_text(encoding="utf-8"))["cv"]
    sections = cv.get("sections", {})
    skills = [SkillIn(name=name.strip(), category=group["label"])
              for group in sections.get("skills", []) for name in _TOP_COMMA.split(group["details"]) if name.strip()]
    experiences = [ExperienceIn(title=e["position"], company=e["company"], start_date=str(e.get("start_date") or ""),
                                end_date=str(e.get("end_date") or ""),
                                description=" ".join(_LINK.sub(r"\1", h) for h in e.get("highlights", [])))
                   for e in sections.get("experience", [])]
    projects = []
    for p in sections.get("projects", []):
        link = _LINK.search(p["name"])
        projects.append(ProjectIn(name=_LINK.sub(r"\1", p["name"]), url=link.group(2) if link else None,
                                  description=" ".join(p.get("highlights", []))))
    educations = [EducationIn(degree=e["degree"], institution=e["institution"], field=e.get("area"),
                              start_year=_year(e.get("start_date")), end_year=_year(e.get("end_date")))
                  for e in sections.get("education", [])]
    return PersonaIn(full_name=cv.get("name"), headline=cv.get("headline"), location=cv.get("location"),
                     summary=" ".join(sections.get("summary", [])), skills=skills, experiences=experiences,
                     projects=projects, educations=educations)



async def bootstrap_user(email: str, *, prepare_limit: int = 10) -> str:
    """Create the HUNT user (daily run on, hosted ATS + Remotive sources) with the persona built from the
    repo resume, for a fresh data set with nothing from the laptop. Returns the new user id."""
    import secrets
    from hunt.auth.models import User, UserSettings
    from hunt.auth.passwords import hash_password
    user = User(email=email.lower(), password_hash=hash_password(secrets.token_urlsafe(24)),
                settings=UserSettings(daily_enabled=True, daily_sources=["greenhouse", "lever", "ashby", "remotive"],
                                      daily_prepare_limit=prepare_limit))
    await user.insert()
    persona = persona_from_resume(RESUME)
    await _collection().replace_one({"_id": str(user.id)}, {
        "_id": str(user.id), "persona": persona.model_dump(mode="json"), "career": None, "people": None,
        "ledger_csv": None, "pushed_at": datetime.now(timezone.utc)}, upsert=True)
    return str(user.id)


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
