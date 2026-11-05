import json
import re
from pathlib import Path

import yaml

from hunt.config import get_settings
from hunt.persona.models import CareerIn, PeopleIn, PersonaIn, PersonClaimIn
from hunt.persona.repo import PersonaRepo


def merge_personas(*personas: PersonaIn) -> PersonaIn:
    """Combine multiple PersonaIn into one, deduplicating skills by name (case-insensitive)."""
    if not personas:
        return PersonaIn()
    base = personas[0].model_copy(deep=True)
    for p in personas[1:]:
        base.full_name = base.full_name or p.full_name
        base.headline = base.headline or p.headline
        base.location = base.location or p.location
        base.summary = base.summary or p.summary
        seen_skill = {s.name.lower() for s in base.skills}
        for s in p.skills:
            if s.name.lower() not in seen_skill:
                base.skills.append(s)
                seen_skill.add(s.name.lower())
        base.experiences.extend(p.experiences)
        base.projects.extend(p.projects)
        base.educations.extend(p.educations)
        base.extracurriculars.extend(p.extracurriculars)
        base.certifications.extend(p.certifications)
    return base


def commit_persona(user_id: str, persona: PersonaIn) -> None:
    PersonaRepo(user_id).upsert(persona)


def sync_career_facts(user_id: str, path: Path | None = None) -> CareerIn:
    """Load the curated career layer (targets, comp, evidence, gaps, prep) into the graph.

    Sibling files named `profile_facts.<source>.yaml` (e.g. generated from GitHub or a
    LinkedIn export) add their evidence / gaps / prep_items to the curated base file.
    """
    path = path or Path(get_settings().persona_dir) / "profile_facts.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for extra in sorted(path.parent.glob(f"{path.stem}.*{path.suffix}")):
        source = extra.name[len(path.stem) + 1:-len(path.suffix)]
        if any(word in source.lower() for word in ("backup", "bak", "old")):
            continue  # a saved copy of the base file, not a source
        more = yaml.safe_load(extra.read_text(encoding="utf-8")) or {}
        for key in ("evidence", "gaps", "prep_items"):
            items = more.get(key) or []
            if not isinstance(items, list):
                raise ValueError(f"{extra.name}: '{key}' must be a list")
            data[key] = (data.get(key) or []) + items
    # Ids are primary keys in the graph; catch a clash here, before anything is deleted.
    for key in ("evidence", "gaps", "prep_items"):
        ids = [item.get("id") for item in data.get(key) or []]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate {key} ids across profile_facts files: {', '.join(dupes)}")
    career = CareerIn.model_validate(data)
    PersonaRepo(user_id).replace_career(career)
    return career


CEOAVATAR_FILE = "ceoavatar-endorsed.json"


def _is_saved_copy(path: Path) -> bool:
    return any(w in ("backup", "bak", "old") for w in re.split(r"[^a-z0-9]+", path.stem.lower()))


def sync_people(user_id: str, people_dir: Path | None = None) -> PeopleIn:
    """Merge the people layer (data/persona/people/*.yaml) into the graph; never deletes.

    Every file is validated and every id checked before anything is written. An optional
    `ceoavatar-endorsed.json` adds endorsed, speaker-verified claims to the person whose
    external_key is "ceoavatar:<personId>"; a claim whose evidence hash changed is marked stale.
    A missing directory or no files is a no-op.
    """
    people_dir = people_dir or Path(get_settings().persona_dir) / "people"
    people = PeopleIn()
    if not people_dir.is_dir():
        return people
    files = sorted(
        f for f in [*people_dir.glob("*.yaml"), *people_dir.glob("*.yml")] if not _is_saved_copy(f)
    )
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        try:
            people.people.extend(PeopleIn.model_validate(data).people)
        except ValueError as e:  # pydantic ValidationError is a ValueError
            raise ValueError(f"{f.name}: {e}") from e
    # Ids are primary keys in the graph; catch a clash here, before anything is written.
    checks = {
        "person": [p.id for p in people.people],
        "interaction": [i.id for p in people.people for i in p.interactions],
        "commitment": [m.id for p in people.people for m in p.commitments],
        "claim": [c.id for p in people.people for c in p.claims],
    }
    for kind, ids in checks.items():
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate {kind} ids across people files: {', '.join(dupes)}")
    _merge_ceoavatar(user_id, people, people_dir / CEOAVATAR_FILE)
    if people.people:
        PersonaRepo(user_id).upsert_people(people)
    return people


def _merge_ceoavatar(user_id: str, people: PeopleIn, path: Path) -> None:
    if not path.is_file():
        return
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path.name}: {e}") from e
    if not isinstance(entries, list):
        raise ValueError(f"{path.name}: expected a list of claims")
    by_key = {p.external_key: p for p in people.people if p.external_key}
    stored = {p.id: {c.id: c for c in p.claims} for p in PersonaRepo(user_id).fetch_people().people}
    seen: set[str] = set()
    for e in entries:
        if not isinstance(e, dict) or e.get("status") != "endorsed" or e.get("speakerVerified") is not True:
            continue
        person = by_key.get(f"ceoavatar:{e.get('personId')}")
        if person is None or not e.get("id") or not e.get("claim"):
            continue  # claims only attach to a person already declared in the people files
        cid = f"ceoavatar::{e['personId']}::{e['id']}"
        old = stored.get(person.id, {}).get(cid)
        seen.add(cid)
        person.claims.append(PersonClaimIn(
            id=cid, claim=e["claim"], status="endorsed", ceoavatar_claim_id=str(e["id"]),
            evidence_hash=e.get("evidenceHash"), source_ref=path.name,
            # None keeps whatever is stored, so a stale flag survives re-syncs until a human clears it.
            stale=True if old and old.evidence_hash != e.get("evidenceHash") else None,
        ))
    # An endorsement that disappeared from the export is no longer vouched for: flag, never delete.
    for person in people.people:
        for cid, old in stored.get(person.id, {}).items():
            if old.ceoavatar_claim_id and cid not in seen:
                person.claims.append(old.model_copy(update={"stale": True}))
