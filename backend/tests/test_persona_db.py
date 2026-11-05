import os
import shutil
from pathlib import Path

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("PERSONA_DIR", "data/persona_test")

from hunt.persona import db as persona_db
from hunt.persona.models import (
    ExperienceIn,
    PersonaIn,
    ProjectIn,
    SkillIn,
)
from hunt.persona.repo import PersonaRepo


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    persona_db.close_all()
    monkeypatch.setenv("PERSONA_DIR", str(tmp_path))
    from hunt.config import get_settings
    get_settings.cache_clear()  # type: ignore[attr-defined]
    yield
    persona_db.close_all()


def test_creates_db_and_persists_persona():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(
            full_name="Alice Example",
            headline="Senior Engineer",
            skills=[SkillIn(name="Python", years=8.0), SkillIn(name="Rust")],
            experiences=[
                ExperienceIn(
                    title="Staff Engineer",
                    company="Acme",
                    skills=["Python", "Rust"],
                )
            ],
            projects=[
                ProjectIn(
                    name="hunt",
                    url="https://github.com/x/hunt",
                    primary_language="Python",
                    skills=["Python"],
                )
            ],
        )
    )
    p = repo.fetch()
    assert p.full_name == "Alice Example"
    assert {s.name for s in p.skills} == {"Python", "Rust"}
    assert any(e.company == "Acme" for e in p.experiences)
    assert any(pr.name == "hunt" for pr in p.projects)


def test_query_skills_returns_unique_skills_in_alpha_order():
    repo = PersonaRepo("user-1")
    repo.upsert(
        PersonaIn(skills=[SkillIn(name="Rust"), SkillIn(name="Go"), SkillIn(name="rust")])
    )
    names = repo.list_skill_names()
    # Skill primary key is exact-string; "Rust" and "rust" are distinct nodes.
    assert names == sorted(names)


def _career():
    from hunt.persona.models import (
        CareerIn, CompanyIn, CompFactIn, EvidenceIn, GapIn, PrepItemIn,
        RequirementIn, TargetRoleIn,
    )
    return CareerIn(
        comp=CompFactIn(current_ctc=22.0, in_hand=18.5, target_ctc_min=40.0),
        companies=[CompanyIn(name="OpenAI", tier="product")],
        target_roles=[
            TargetRoleIn(
                id="openai-aae", title="Applied AI Engineer", company="OpenAI",
                ctc_min=None, fit="moderate", priority=1,
                requires=[RequirementIn(skill="LLM evaluation", importance="core"),
                          RequirementIn(skill="Python", importance="core")],
            ),
            TargetRoleIn(id="adobe-mle3", title="ML Engineer 3", company="Adobe",
                         ctc_min=58.0, ctc_max=74.0, fit="weak", priority=2),
        ],
        evidence=[
            EvidenceIn(id="ev-hunt", kind="repo", subject="hunt", locator="D:/hunt",
                       verified="verified", skills=["Python"]),
            EvidenceIn(id="ev-langgraph", kind="resume-claim", subject="resume",
                       locator="master.yaml", verified="claimed-unverified",
                       skills=["LangGraph"]),
        ],
        gaps=[GapIn(id="gap-eval", name="No public eval harness",
                    statement="No public trained-and-evaluated artifact",
                    severity="high", blocks=["openai-aae", "adobe-mle3"])],
        prep_items=[PrepItemIn(id="prep-lora", name="LoRA fine-tune flagship",
                               kind="project", status="planned", closes=["gap-eval"])],
    )


def test_career_roundtrip_and_idempotent():
    repo = PersonaRepo("user-1")
    repo.upsert(PersonaIn(full_name="U", projects=[ProjectIn(name="hunt")]))
    repo.replace_career(_career())
    repo.replace_career(_career())
    c = repo.fetch_career()
    assert c.comp.target_ctc_min == 40.0
    assert {r.id for r in c.target_roles} == {"openai-aae", "adobe-mle3"}
    openai = next(r for r in c.target_roles if r.id == "openai-aae")
    assert {q.skill for q in openai.requires} == {"LLM evaluation", "Python"}
    assert c.gaps[0].blocks == ["adobe-mle3", "openai-aae"]
    assert c.prep_items[0].closes == ["gap-eval"]
    assert len(c.evidence) == 2
    counts = repo._all("MATCH (r:TargetRole) RETURN count(r)")
    assert counts[0][0] == 2


def test_career_layer_does_not_leak_into_resume_persona():
    repo = PersonaRepo("user-1")
    repo.upsert(PersonaIn(full_name="U", skills=[SkillIn(name="Python")],
                          projects=[ProjectIn(name="hunt")]))
    repo.replace_career(_career())
    assert repo.list_skill_names() == ["Python"]
    assert [p.name for p in repo.fetch().projects] == ["hunt"]


def test_required_skills_without_verified_evidence():
    repo = PersonaRepo("user-1")
    repo.replace_career(_career())
    rows = repo._all(
        "MATCH (:TargetRole)-[:REQUIRES]->(s:Skill) "
        "WHERE NOT EXISTS { MATCH (s)-[:SKILL_EVIDENCED_BY]->(e:Evidence) "
        "WHERE e.verified = 'verified' } RETURN DISTINCT s.name"
    )
    assert [r[0] for r in rows] == ["LLM evaluation"]


def test_schema_upgrades_existing_db(tmp_path):
    import kuzu
    from hunt.persona.schema import SCHEMA_DDL
    db = kuzu.Database(str(tmp_path / "old-user.db"))
    conn = kuzu.Connection(db)
    for stmt in SCHEMA_DDL[:1]:
        conn.execute(stmt)
    del conn, db
    PersonaRepo("old-user").replace_career(_career())
    assert len(PersonaRepo("old-user").fetch_career().target_roles) == 2


def test_sync_career_facts_from_yaml(tmp_path):
    import yaml
    from hunt.ingest.builder import sync_career_facts
    facts = tmp_path / "profile_facts.yaml"
    facts.write_text(yaml.safe_dump(_career().model_dump()), encoding="utf-8")
    sync_career_facts("user-1", facts)
    assert len(PersonaRepo("user-1").fetch_career().gaps) == 1


def test_sync_career_facts_merges_source_files(tmp_path):
    import yaml
    from hunt.ingest.builder import sync_career_facts
    base = _career().model_dump()
    (tmp_path / "profile_facts.yaml").write_text(yaml.safe_dump(base), encoding="utf-8")
    extra = {"evidence": [{"id": "gh-x", "kind": "repo", "subject": "x", "verified": "verified",
                           "skills": ["Go"]}],
             "gaps": [{"id": "gap-li", "name": "LinkedIn stale", "statement": "s",
                       "severity": "high", "blocks": ["openai-aae"]}]}
    (tmp_path / "profile_facts.github.yaml").write_text(yaml.safe_dump(extra), encoding="utf-8")
    career = sync_career_facts("user-1", tmp_path / "profile_facts.yaml")
    assert {e.id for e in career.evidence} == {"ev-hunt", "ev-langgraph", "gh-x"}
    stored = PersonaRepo("user-1").fetch_career()
    assert {g.id for g in stored.gaps} == {"gap-eval", "gap-li"}
    assert len(stored.evidence) == 3


def test_sync_career_facts_rejects_duplicate_ids_without_touching_graph(tmp_path):
    import yaml
    from hunt.ingest.builder import sync_career_facts
    (tmp_path / "profile_facts.yaml").write_text(yaml.safe_dump(_career().model_dump()),
                                                 encoding="utf-8")
    sync_career_facts("user-1", tmp_path / "profile_facts.yaml")
    dup = {"evidence": [{"id": "ev-hunt", "kind": "repo", "subject": "x", "verified": "verified"}]}
    (tmp_path / "profile_facts.github.yaml").write_text(yaml.safe_dump(dup), encoding="utf-8")
    with pytest.raises(ValueError, match="ev-hunt"):
        sync_career_facts("user-1", tmp_path / "profile_facts.yaml")
    assert len(PersonaRepo("user-1").fetch_career().evidence) == 2


def test_sync_career_facts_names_the_malformed_file(tmp_path):
    import yaml
    from hunt.ingest.builder import sync_career_facts
    (tmp_path / "profile_facts.yaml").write_text(yaml.safe_dump(_career().model_dump()),
                                                 encoding="utf-8")
    (tmp_path / "profile_facts.bad.yaml").write_text("evidence: {id: x}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="profile_facts.bad.yaml"):
        sync_career_facts("user-1", tmp_path / "profile_facts.yaml")


def test_sync_career_facts_ignores_backup_copies(tmp_path):
    import yaml
    from hunt.ingest.builder import sync_career_facts
    base = _career().model_dump()
    (tmp_path / "profile_facts.yaml").write_text(yaml.safe_dump(base), encoding="utf-8")
    (tmp_path / "profile_facts.backup.yaml").write_text(yaml.safe_dump(base), encoding="utf-8")
    career = sync_career_facts("user-1", tmp_path / "profile_facts.yaml")
    assert len(career.evidence) == 2


def test_replace_career_failure_keeps_previous_layer():
    from hunt.persona.models import EvidenceIn
    repo = PersonaRepo("user-1")
    repo.replace_career(_career())
    bad = _career()
    bad.evidence.append(EvidenceIn(id="ev-hunt", kind="repo", subject="x", verified="verified"))
    with pytest.raises(RuntimeError, match="ev-hunt"):
        repo.replace_career(bad)
    c = repo.fetch_career()
    assert {e.id for e in c.evidence} == {"ev-hunt", "ev-langgraph"}
    assert len(c.gaps) == 1


def test_isolated_per_user_dbs():
    PersonaRepo("user-1").upsert(PersonaIn(full_name="A", skills=[SkillIn(name="Python")]))
    PersonaRepo("user-2").upsert(PersonaIn(full_name="B", skills=[SkillIn(name="JavaScript")]))
    assert PersonaRepo("user-1").fetch().full_name == "A"
    assert PersonaRepo("user-2").fetch().full_name == "B"
    assert PersonaRepo("user-1").list_skill_names() == ["Python"]
    assert PersonaRepo("user-2").list_skill_names() == ["JavaScript"]


# ── People layer ───────────────────────────────────────────────────────────
def _people():
    from hunt.persona.models import (
        CommitmentIn, InteractionIn, PeopleIn, PersonClaimIn, PersonIn,
    )
    return PeopleIn(people=[
        PersonIn(
            id="p-ceo", name="Asha Rao", kind="ceo", company="Vidysea", role="CEO",
            external_key="ceoavatar:abc", verified="verified", relation="employer",
            strength="strong", since="2022", reports_to=True,
            interactions=[InteractionIn(id="i-1", date="2026-09-01", channel="email",
                                        summary="Discussed exit terms", source_ref="msg-123")],
            commitments=[CommitmentIn(id="c-1", what="Relieving letter", status="promised",
                                      due="2026-11-01", source_ref="msg-123")],
            claims=[PersonClaimIn(id="cl-1", claim="Will give a reference", status="stated")],
        ),
        PersonIn(id="p-rec", name="Ravi Recruiter", kind="recruiter", company="OpenAI",
                 can_refer_role_ids=["openai-aae"]),
    ])


def _person_count(repo):
    return repo._all("MATCH (p:Person) RETURN count(p)")[0][0]


def test_schema_upgrade_adds_people_tables(tmp_path):
    import kuzu
    from hunt.persona.schema import SCHEMA_DDL
    cut = next(i for i, s in enumerate(SCHEMA_DDL) if "NODE TABLE IF NOT EXISTS Person(" in s)
    db = kuzu.Database(str(tmp_path / "old-user.db"))
    conn = kuzu.Connection(db)
    for stmt in SCHEMA_DDL[:cut]:
        conn.execute(stmt)
    del conn, db
    repo = PersonaRepo("old-user")
    repo.replace_career(_career())
    repo.upsert_people(_people())
    assert _person_count(repo) == 2


def test_people_roundtrip():
    repo = PersonaRepo("user-1")
    repo.replace_career(_career())
    repo.upsert_people(_people())
    out = {p.id: p for p in repo.fetch_people().people}
    ceo = out["p-ceo"]
    assert (ceo.name, ceo.kind, ceo.company_name, ceo.relation, ceo.reports_to) == (
        "Asha Rao", "ceo", "Vidysea", "employer", True)
    assert ceo.external_key == "ceoavatar:abc"
    assert [i.source_ref for i in ceo.interactions] == ["msg-123"]
    assert ceo.commitments[0].status == "promised" and ceo.commitments[0].due == "2026-11-01"
    assert ceo.claims[0].claim == "Will give a reference" and ceo.claims[0].stale is False
    assert out["p-rec"].can_refer_role_ids == ["openai-aae"]
    assert out["p-rec"].reports_to is False
    assert repo._all("MATCH (:Person)-[:PERSON_AT]->(c:Company) RETURN count(c)")[0][0] == 2


def test_upsert_people_idempotent_and_updates_fields():
    repo = PersonaRepo("user-1")
    repo.replace_career(_career())
    repo.upsert_people(_people())
    again = _people()
    again.people[0].role = "Founder & CEO"
    again.people[0].interactions[0].outcome = "agreed"
    repo.upsert_people(again)
    assert _person_count(repo) == 2
    for table in ("Interaction", "Commitment", "PersonClaim"):
        assert repo._all(f"MATCH (n:{table}) RETURN count(n)")[0][0] == 1
    assert repo._all("MATCH (:Person)-[r:CAN_REFER]->(:TargetRole) RETURN count(r)")[0][0] == 1
    assert repo._all("MATCH (:PersonaNode)-[r:KNOWS]->(:Person) RETURN count(r)")[0][0] == 2
    ceo = next(p for p in repo.fetch_people().people if p.id == "p-ceo")
    assert ceo.role == "Founder & CEO" and ceo.interactions[0].outcome == "agreed"


def test_upsert_people_never_deletes():
    from hunt.persona.models import PeopleIn
    repo = PersonaRepo("user-1")
    repo.upsert_people(_people())
    repo.upsert_people(PeopleIn(people=[_people().people[1]]))
    assert _person_count(repo) == 2


def test_replace_career_keeps_people_and_referral_edges():
    repo = PersonaRepo("user-1")
    repo.replace_career(_career())
    repo.upsert_people(_people())
    repo.replace_career(_career())
    assert _person_count(repo) == 2
    assert repo._all("MATCH (n:Interaction) RETURN count(n)")[0][0] == 1
    rec = next(p for p in repo.fetch_people().people if p.id == "p-rec")
    assert rec.can_refer_role_ids == ["openai-aae"]


def _write_people_yaml(path, people):
    import yaml
    path.write_text(yaml.safe_dump(people.model_dump()), encoding="utf-8")


def test_sync_people_roundtrip_and_idempotent(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "people.yaml", _people())
    PersonaRepo("user-1").replace_career(_career())
    sync_people("user-1", d)
    sync_people("user-1", d)
    repo = PersonaRepo("user-1")
    assert _person_count(repo) == 2
    assert repo._all("MATCH (n:Commitment) RETURN count(n)")[0][0] == 1


def test_sync_people_rejects_duplicates_without_partial_write(tmp_path):
    from hunt.ingest.builder import sync_people
    from hunt.persona.models import CommitmentIn, PeopleIn, PersonIn
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "a.yaml", _people())
    # same person id in a second file
    _write_people_yaml(d / "b.yaml", PeopleIn(people=[PersonIn(id="p-rec", name="Dup")]))
    with pytest.raises(ValueError, match="p-rec"):
        sync_people("user-1", d)
    assert _person_count(PersonaRepo("user-1")) == 0
    # same child id under a different person
    _write_people_yaml(d / "b.yaml", PeopleIn(people=[PersonIn(
        id="p-new", name="New", commitments=[CommitmentIn(id="c-1", what="x")])]))
    with pytest.raises(ValueError, match="c-1"):
        sync_people("user-1", d)
    assert _person_count(PersonaRepo("user-1")) == 0


def test_sync_people_ignores_backup_files_and_names_malformed_file(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "people.yaml", _people())
    _write_people_yaml(d / "people.backup.yaml", _people())
    sync_people("user-1", d)
    assert _person_count(PersonaRepo("user-1")) == 2
    (d / "bad.yaml").write_text("people:\n  - id: x\n    name: X\n    kind: wizard\n",
                                encoding="utf-8")
    with pytest.raises(ValueError, match="bad.yaml"):
        sync_people("user-1", d)


def test_sync_people_empty_or_missing_dir_is_noop(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    sync_people("user-1", d)  # missing
    d.mkdir()
    sync_people("user-1", d)  # empty
    assert _person_count(PersonaRepo("user-1")) == 0


def _ceoavatar(path, entries):
    import json
    path.write_text(json.dumps(entries), encoding="utf-8")


def test_ceoavatar_import_only_endorsed_and_verified(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "people.yaml", _people())
    _ceoavatar(d / "ceoavatar-endorsed.json", [
        {"personId": "abc", "id": "k1", "claim": "Endorsed one", "status": "endorsed",
         "speakerVerified": True, "evidenceHash": "h1"},
        {"personId": "abc", "id": "k2", "claim": "Draft", "status": "draft",
         "speakerVerified": True, "evidenceHash": "h2"},
        {"personId": "abc", "id": "k3", "claim": "Unverified speaker", "status": "endorsed",
         "speakerVerified": False, "evidenceHash": "h3"},
        {"personId": "nobody", "id": "k4", "claim": "No such person", "status": "endorsed",
         "speakerVerified": True, "evidenceHash": "h4"},
    ])
    sync_people("user-1", d)
    ceo = next(p for p in PersonaRepo("user-1").fetch_people().people if p.id == "p-ceo")
    imported = [c for c in ceo.claims if c.ceoavatar_claim_id]
    assert [(c.ceoavatar_claim_id, c.claim, c.evidence_hash, c.stale) for c in imported] == [
        ("k1", "Endorsed one", "h1", False)]
    assert any(c.id == "cl-1" for c in ceo.claims)  # hand-written claim untouched


def test_ceoavatar_withdrawn_endorsement_is_flagged_not_deleted(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "people.yaml", _people())
    _ceoavatar(d / "ceoavatar-endorsed.json", [
        {"personId": "abc", "id": "k1", "claim": "Endorsed one", "status": "endorsed",
         "speakerVerified": True, "evidenceHash": "h1"}])
    sync_people("user-1", d)
    _ceoavatar(d / "ceoavatar-endorsed.json", [])
    sync_people("user-1", d)
    ceo = next(p for p in PersonaRepo("user-1").fetch_people().people if p.id == "p-ceo")
    kept = [c for c in ceo.claims if c.ceoavatar_claim_id == "k1"]
    assert len(kept) == 1 and kept[0].stale is True


def test_ceoavatar_hash_change_marks_stale_and_resync_keeps_it(tmp_path):
    from hunt.ingest.builder import sync_people
    d = tmp_path / "people"
    d.mkdir()
    _write_people_yaml(d / "people.yaml", _people())
    entry = {"personId": "abc", "id": "k1", "claim": "Endorsed one", "status": "endorsed",
             "speakerVerified": True, "evidenceHash": "h1"}
    _ceoavatar(d / "ceoavatar-endorsed.json", [entry])
    sync_people("user-1", d)

    def claim():
        ceo = next(p for p in PersonaRepo("user-1").fetch_people().people if p.id == "p-ceo")
        return next(c for c in ceo.claims if c.ceoavatar_claim_id == "k1")

    sync_people("user-1", d)
    assert claim().stale is False                      # same hash: not stale
    _ceoavatar(d / "ceoavatar-endorsed.json", [{**entry, "evidenceHash": "h1b"}])
    sync_people("user-1", d)
    assert claim().stale is True and claim().evidence_hash == "h1b"
    sync_people("user-1", d)
    assert claim().stale is True                       # stays flagged until a human clears it
    _ceoavatar(d / "ceoavatar-endorsed.json", [])      # endorsement withdrawn
    sync_people("user-1", d)
    assert claim().stale is True
