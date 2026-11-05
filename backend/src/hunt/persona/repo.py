from datetime import datetime, timezone
from uuid import uuid4

from hunt.persona.db import get_connection
from hunt.persona.models import (
    CareerIn,
    CertificationIn,
    CompanyIn,
    CompFactIn,
    EvidenceIn,
    CommitmentIn,
    GapIn,
    InteractionIn,
    PeopleIn,
    PersonClaimIn,
    PersonIn,
    PrepItemIn,
    RequirementIn,
    TargetRoleIn,
    EducationIn,
    ExperienceIn,
    ExtracurricularIn,
    PersonaIn,
    PersonaOut,
    ProjectIn,
    SkillIn,
)


class PersonaRepo:
    """Write + read API on top of the per-user Kuzu graph."""

    def __init__(self, user_id: str) -> None:
        self.user_id = user_id
        self.conn = get_connection(user_id)

    # ── Writes ─────────────────────────────────────────────
    def upsert(self, persona: PersonaIn) -> None:
        now = datetime.now(timezone.utc)
        self.conn.execute(
            "MERGE (p:PersonaNode {id: $id}) "
            "SET p.user_id = $uid, p.full_name = $name, p.headline = $headline, "
            "p.location = $loc, p.summary = $summary, p.updated_at = $now",
            {
                "id": self.user_id,
                "uid": self.user_id,
                "name": persona.full_name,
                "headline": persona.headline,
                "loc": persona.location,
                "summary": persona.summary,
                "now": now,
            },
        )
        for s in persona.skills:
            self._add_skill(s)
        for e in persona.experiences:
            self._add_experience(e)
        for pr in persona.projects:
            self._add_project(pr)
        for ed in persona.educations:
            self._add_education(ed)
        for x in persona.extracurriculars:
            self._add_extracurricular(x)
        for c in persona.certifications:
            self._add_certification(c)

    def _add_skill(self, s: SkillIn) -> None:
        self.conn.execute(
            "MERGE (sk:Skill {name: $n}) "
            "SET sk.category = coalesce($cat, sk.category), "
            "sk.years = coalesce($y, sk.years)",
            {"n": s.name, "cat": s.category, "y": s.years},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $id}), (sk:Skill {name: $n}) "
            "MERGE (p)-[:HAS_SKILL]->(sk)",
            {"id": self.user_id, "n": s.name},
        )

    def _add_experience(self, e: ExperienceIn) -> None:
        eid = f"exp::{self.user_id}::{e.company}::{e.title}::{e.start_date or ''}"
        self.conn.execute(
            "MERGE (e:Experience {id: $id}) "
            "SET e.title = $t, e.company = $c, e.start_date = $sd, "
            "e.end_date = $ed, e.description = $d",
            {
                "id": eid,
                "t": e.title,
                "c": e.company,
                "sd": e.start_date,
                "ed": e.end_date,
                "d": e.description,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (e:Experience {id: $eid}) "
            "MERGE (p)-[:WORKED_AT]->(e)",
            {"uid": self.user_id, "eid": eid},
        )
        for sname in e.skills:
            self.conn.execute("MERGE (sk:Skill {name: $n})", {"n": sname})
            self.conn.execute(
                "MATCH (sk:Skill {name: $n}), (e:Experience {id: $eid}) "
                "MERGE (sk)-[:DEMONSTRATED_AT {evidence: $ev}]->(e)",
                {"n": sname, "eid": eid, "ev": e.title},
            )

    def _add_project(self, pr: ProjectIn) -> None:
        pid = f"proj::{self.user_id}::{pr.name}"
        self.conn.execute(
            "MERGE (p:Project {id: $id}) "
            "SET p.name = $n, p.url = $u, p.description = $d, "
            "p.impact = $i, p.stars = $s, p.primary_language = $pl",
            {
                "id": pid,
                "n": pr.name,
                "u": pr.url,
                "d": pr.description,
                "i": pr.impact,
                "s": pr.stars,
                "pl": pr.primary_language,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (pr:Project {id: $pid}) "
            "MERGE (p)-[:BUILT]->(pr)",
            {"uid": self.user_id, "pid": pid},
        )
        for sname in pr.skills:
            self.conn.execute("MERGE (sk:Skill {name: $n})", {"n": sname})
            self.conn.execute(
                "MATCH (sk:Skill {name: $n}), (pr:Project {id: $pid}) "
                "MERGE (sk)-[:USED_IN {evidence: $ev}]->(pr)",
                {"n": sname, "pid": pid, "ev": pr.name},
            )

    def _add_education(self, ed: EducationIn) -> None:
        eid = f"edu::{self.user_id}::{ed.institution}::{ed.degree}::{ed.start_year or ''}"
        self.conn.execute(
            "MERGE (e:Education {id: $id}) "
            "SET e.degree = $d, e.institution = $i, e.field = $f, "
            "e.start_year = $sy, e.end_year = $ey",
            {
                "id": eid,
                "d": ed.degree,
                "i": ed.institution,
                "f": ed.field,
                "sy": ed.start_year,
                "ey": ed.end_year,
            },
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (e:Education {id: $eid}) "
            "MERGE (p)-[:STUDIED_AT]->(e)",
            {"uid": self.user_id, "eid": eid},
        )

    def _add_extracurricular(self, x: ExtracurricularIn) -> None:
        xid = f"xc::{self.user_id}::{x.activity}::{x.start_year or ''}"
        self.conn.execute(
            "MERGE (x:Extracurricular {id: $id}) "
            "SET x.activity = $a, x.role = $r, x.start_year = $sy, x.end_year = $ey",
            {"id": xid, "a": x.activity, "r": x.role, "sy": x.start_year, "ey": x.end_year},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (x:Extracurricular {id: $xid}) "
            "MERGE (p)-[:PARTICIPATED_IN]->(x)",
            {"uid": self.user_id, "xid": xid},
        )

    def _add_certification(self, c: CertificationIn) -> None:
        cid = f"cert::{self.user_id}::{c.name}::{c.year or ''}"
        self.conn.execute(
            "MERGE (c:Certification {id: $id}) "
            "SET c.name = $n, c.issuer = $i, c.year = $y",
            {"id": cid, "n": c.name, "i": c.issuer, "y": c.year},
        )
        self.conn.execute(
            "MATCH (p:PersonaNode {id: $uid}), (c:Certification {id: $cid}) "
            "MERGE (p)-[:HOLDS]->(c)",
            {"uid": self.user_id, "cid": cid},
        )

    # ── Career layer ───────────────────────────────────────
    _CAREER_TABLES = ("TargetRole", "Evidence", "Gap", "PrepItem", "CompFact")

    def replace_career(self, career: CareerIn) -> None:
        """Replace the whole career layer; the facts file is its single source of truth.

        Runs in one transaction, so a failed write leaves the previous layer in place.
        """
        c = self.conn
        c.execute("BEGIN TRANSACTION")
        try:
            self._write_career(career)
        except Exception:
            try:
                c.execute("ROLLBACK")
            except RuntimeError:
                pass  # Kuzu already aborted the transaction; keep the original error
            raise
        c.execute("COMMIT")

    def _write_career(self, career: CareerIn) -> None:
        c = self.conn
        c.execute("MERGE (p:PersonaNode {id: $id}) SET p.user_id = $id", {"id": self.user_id})
        # People are merge-only and survive; deleting the roles would drop their referral edges,
        # so remember them and re-link whichever roles come back.
        referrals = self._rows("MATCH (x:Person)-[:CAN_REFER]->(r:TargetRole) RETURN x.id, r.id", {})
        for table in self._CAREER_TABLES:
            c.execute(f"MATCH (n:{table}) DETACH DELETE n")

        if career.comp:
            cf = career.comp
            c.execute(
                "CREATE (f:CompFact {id: $id, currency: $cur, current_ctc: $ctc, "
                "in_hand: $ih, target_ctc_min: $t, note: $n})",
                {"id": f"comp::{self.user_id}", "cur": cf.currency, "ctc": cf.current_ctc,
                 "ih": cf.in_hand, "t": cf.target_ctc_min, "n": cf.note},
            )
            c.execute(
                "MATCH (p:PersonaNode {id: $uid}), (f:CompFact {id: $fid}) CREATE (p)-[:EARNS]->(f)",
                {"uid": self.user_id, "fid": f"comp::{self.user_id}"},
            )

        for co in career.companies:
            c.execute("MERGE (co:Company {name: $n}) SET co.tier = $t", {"n": co.name, "t": co.tier})

        for r in career.target_roles:
            c.execute(
                "CREATE (r:TargetRole {id: $id, title: $t, level: $lv, location: $loc, url: $u, "
                "ctc_min: $cmin, ctc_max: $cmax, base_min: $bmin, base_max: $bmax, "
                "comp_confidence: $cc, fit: $fit, priority: $pr, notes: $n})",
                {"id": r.id, "t": r.title, "lv": r.level, "loc": r.location, "u": r.url,
                 "cmin": r.ctc_min, "cmax": r.ctc_max, "bmin": r.base_min, "bmax": r.base_max,
                 "cc": r.comp_confidence, "fit": r.fit, "pr": r.priority, "n": r.notes},
            )
            c.execute("MERGE (co:Company {name: $n})", {"n": r.company})
            c.execute(
                "MATCH (p:PersonaNode {id: $uid}), (r:TargetRole {id: $rid}), (co:Company {name: $co}) "
                "CREATE (p)-[:TARGETS]->(r), (r)-[:AT_COMPANY]->(co)",
                {"uid": self.user_id, "rid": r.id, "co": r.company},
            )
            for q in r.requires:
                c.execute("MERGE (s:Skill {name: $n})", {"n": q.skill})
                c.execute(
                    "MATCH (r:TargetRole {id: $rid}), (s:Skill {name: $n}) "
                    "CREATE (r)-[:REQUIRES {importance: $i}]->(s)",
                    {"rid": r.id, "n": q.skill, "i": q.importance},
                )

        for pid, rid in referrals:
            c.execute(
                "MATCH (x:Person {id: $pid}), (r:TargetRole {id: $rid}) MERGE (x)-[:CAN_REFER]->(r)",
                {"pid": pid, "rid": rid},
            )

        for e in career.evidence:
            c.execute(
                "CREATE (e:Evidence {id: $id, kind: $k, subject: $s, locator: $l, "
                "verified: $v, date: $d, note: $n})",
                {"id": e.id, "k": e.kind, "s": e.subject, "l": e.locator, "v": e.verified,
                 "d": e.date, "n": e.note},
            )
            # Links only to a project already on the resume; never creates a BUILT edge.
            c.execute(
                "MATCH (:PersonaNode {id: $uid})-[:BUILT]->(p:Project {name: $s}), "
                "(e:Evidence {id: $eid}) CREATE (p)-[:PROJECT_EVIDENCED_BY]->(e)",
                {"uid": self.user_id, "s": e.subject, "eid": e.id},
            )
            for sname in e.skills:
                c.execute("MERGE (s:Skill {name: $n})", {"n": sname})
                c.execute(
                    "MATCH (s:Skill {name: $n}), (e:Evidence {id: $eid}) "
                    "CREATE (s)-[:SKILL_EVIDENCED_BY]->(e)",
                    {"n": sname, "eid": e.id},
                )

        for g in career.gaps:
            c.execute(
                "CREATE (g:Gap {id: $id, name: $n, statement: $st, severity: $sv})",
                {"id": g.id, "n": g.name, "st": g.statement, "sv": g.severity},
            )
            c.execute(
                "MATCH (p:PersonaNode {id: $uid}), (g:Gap {id: $gid}) CREATE (p)-[:HAS_GAP]->(g)",
                {"uid": self.user_id, "gid": g.id},
            )
            for rid in g.blocks:
                c.execute(
                    "MATCH (g:Gap {id: $gid}), (r:TargetRole {id: $rid}) CREATE (g)-[:BLOCKS]->(r)",
                    {"gid": g.id, "rid": rid},
                )

        for pi in career.prep_items:
            c.execute(
                "CREATE (x:PrepItem {id: $id, name: $n, kind: $k, status: $s, eta: $eta, note: $note})",
                {"id": pi.id, "n": pi.name, "k": pi.kind, "s": pi.status, "eta": pi.eta,
                 "note": pi.note},
            )
            for gid in pi.closes:
                c.execute(
                    "MATCH (x:PrepItem {id: $pid}), (g:Gap {id: $gid}) CREATE (x)-[:CLOSES]->(g)",
                    {"pid": pi.id, "gid": gid},
                )

    def fetch_career(self) -> CareerIn:
        comp_rows = self._all(
            "MATCH (:PersonaNode {id: $id})-[:EARNS]->(f:CompFact) "
            "RETURN f.currency, f.current_ctc, f.in_hand, f.target_ctc_min, f.note"
        )
        comp = (
            CompFactIn(currency=r[0], current_ctc=r[1], in_hand=r[2], target_ctc_min=r[3], note=r[4])
            for r in comp_rows
        )
        roles = []
        for r in self._all(
            "MATCH (:PersonaNode {id: $id})-[:TARGETS]->(r:TargetRole)-[:AT_COMPANY]->(co:Company) "
            "RETURN r.id, r.title, co.name, r.level, r.location, r.url, r.ctc_min, r.ctc_max, "
            "r.base_min, r.base_max, r.comp_confidence, r.fit, r.priority, r.notes "
            "ORDER BY r.priority, r.id"
        ):
            reqs = [
                RequirementIn(skill=q[0], importance=q[1])
                for q in self._rows(
                    "MATCH (r:TargetRole {id: $rid})-[q:REQUIRES]->(s:Skill) "
                    "RETURN s.name, q.importance ORDER BY s.name",
                    {"rid": r[0]},
                )
            ]
            roles.append(TargetRoleIn(
                id=r[0], title=r[1], company=r[2], level=r[3], location=r[4], url=r[5],
                ctc_min=r[6], ctc_max=r[7], base_min=r[8], base_max=r[9],
                comp_confidence=r[10], fit=r[11], priority=r[12], notes=r[13], requires=reqs,
            ))
        companies = [
            CompanyIn(name=r[0], tier=r[1])
            for r in self._all("MATCH (co:Company) RETURN co.name, co.tier ORDER BY co.name")
        ]
        evidence = [
            EvidenceIn(
                id=r[0], kind=r[1], subject=r[2], locator=r[3], verified=r[4], date=r[5], note=r[6],
                skills=[s[0] for s in self._rows(
                    "MATCH (s:Skill)-[:SKILL_EVIDENCED_BY]->(e:Evidence {id: $eid}) "
                    "RETURN s.name ORDER BY s.name", {"eid": r[0]})],
            )
            for r in self._all(
                "MATCH (e:Evidence) RETURN e.id, e.kind, e.subject, e.locator, e.verified, "
                "e.date, e.note ORDER BY e.id"
            )
        ]
        gaps = [
            GapIn(
                id=r[0], name=r[1], statement=r[2], severity=r[3],
                blocks=[b[0] for b in self._rows(
                    "MATCH (g:Gap {id: $gid})-[:BLOCKS]->(r:TargetRole) RETURN r.id ORDER BY r.id",
                    {"gid": r[0]})],
            )
            for r in self._all(
                "MATCH (:PersonaNode {id: $id})-[:HAS_GAP]->(g:Gap) "
                "RETURN g.id, g.name, g.statement, g.severity ORDER BY g.id"
            )
        ]
        prep = [
            PrepItemIn(
                id=r[0], name=r[1], kind=r[2], status=r[3], eta=r[4], note=r[5],
                closes=[g[0] for g in self._rows(
                    "MATCH (x:PrepItem {id: $pid})-[:CLOSES]->(g:Gap) RETURN g.id ORDER BY g.id",
                    {"pid": r[0]})],
            )
            for r in self._all(
                "MATCH (x:PrepItem) RETURN x.id, x.name, x.kind, x.status, x.eta, x.note ORDER BY x.id"
            )
        ]
        return CareerIn(
            comp=next(comp, None), companies=companies, target_roles=roles,
            evidence=evidence, gaps=gaps, prep_items=prep,
        )

    # ── People layer ───────────────────────────────────────
    def upsert_people(self, people: PeopleIn) -> None:
        """Merge people into the graph; never deletes. One transaction, so a failure writes nothing."""
        c = self.conn
        c.execute("BEGIN TRANSACTION")
        try:
            c.execute("MERGE (p:PersonaNode {id: $id}) SET p.user_id = $id", {"id": self.user_id})
            for person in people.people:
                self._write_person(person)
        except Exception:
            try:
                c.execute("ROLLBACK")
            except RuntimeError:
                pass  # Kuzu already aborted the transaction; keep the original error
            raise
        c.execute("COMMIT")

    def _write_person(self, x: PersonIn) -> None:
        c = self.conn
        c.execute(
            "MERGE (x:Person {id: $id}) SET x.external_key = $ek, x.name = $n, x.kind = $k, "
            "x.company = $co, x.role = $r, x.location = $loc, x.source = $src, "
            "x.verified = $v, x.notes = $notes, x.updated = $upd",
            {"id": x.id, "ek": x.external_key, "n": x.name, "k": x.kind, "co": x.company,
             "r": x.role, "loc": x.location, "src": x.source, "v": x.verified,
             "notes": x.notes, "upd": x.updated},
        )
        c.execute(
            "MATCH (p:PersonaNode {id: $uid}), (x:Person {id: $id}) "
            "MERGE (p)-[k:KNOWS]->(x) SET k.relation = $rel, k.strength = $st, k.since = $since",
            {"uid": self.user_id, "id": x.id, "rel": x.relation, "st": x.strength, "since": x.since},
        )
        if x.reports_to:
            c.execute(
                "MATCH (p:PersonaNode {id: $uid}), (x:Person {id: $id}) MERGE (p)-[:REPORTS_TO]->(x)",
                {"uid": self.user_id, "id": x.id},
            )
        company = x.company_name or x.company
        if company:
            c.execute("MERGE (co:Company {name: $n})", {"n": company})
            # A person works at one company: moving them replaces the edge instead of adding one.
            c.execute("MATCH (x:Person {id: $id})-[r:PERSON_AT]->(:Company) DELETE r", {"id": x.id})
            c.execute(
                "MATCH (x:Person {id: $id}), (co:Company {name: $n}) MERGE (x)-[:PERSON_AT]->(co)",
                {"id": x.id, "n": company},
            )
        for i in x.interactions:
            c.execute(
                "MERGE (i:Interaction {id: $id}) SET i.date = $d, i.channel = $ch, "
                "i.summary = $s, i.outcome = $o, i.source_ref = $sr",
                {"id": i.id, "d": i.date, "ch": i.channel, "s": i.summary, "o": i.outcome,
                 "sr": i.source_ref},
            )
            c.execute(
                "MATCH (x:Person {id: $pid}), (i:Interaction {id: $id}) MERGE (x)-[:HAD]->(i)",
                {"pid": x.id, "id": i.id},
            )
        for m in x.commitments:
            c.execute(
                "MERGE (m:Commitment {id: $id}) SET m.what = $w, m.amount = $a, m.due = $d, "
                "m.status = $s, m.source_ref = $sr, m.verified = $v",
                {"id": m.id, "w": m.what, "a": m.amount, "d": m.due, "s": m.status,
                 "sr": m.source_ref, "v": m.verified},
            )
            c.execute(
                "MATCH (x:Person {id: $pid}), (m:Commitment {id: $id}) MERGE (x)-[:OWES]->(m)",
                {"pid": x.id, "id": m.id},
            )
        for cl in x.claims:
            c.execute(
                "MERGE (k:PersonClaim {id: $id}) SET k.claim = $cl, k.status = $s, "
                "k.ceoavatar_claim_id = $cid, k.evidence_hash = $h, k.source_ref = $sr, "
                "k.stale = coalesce($stale, k.stale, false)",
                {"id": cl.id, "cl": cl.claim, "s": cl.status, "cid": cl.ceoavatar_claim_id,
                 "h": cl.evidence_hash, "sr": cl.source_ref, "stale": cl.stale},
            )
            c.execute(
                "MATCH (x:Person {id: $pid}), (k:PersonClaim {id: $id}) MERGE (x)-[:HOLDS_VIEW]->(k)",
                {"pid": x.id, "id": cl.id},
            )
        # Roles that are not in the graph yet simply do not match; sync career first.
        for rid in x.can_refer_role_ids:
            c.execute(
                "MATCH (x:Person {id: $pid}), (r:TargetRole {id: $rid}) MERGE (x)-[:CAN_REFER]->(r)",
                {"pid": x.id, "rid": rid},
            )

    def fetch_people(self) -> PeopleIn:
        people = []
        for r in self._all(
            "MATCH (x:Person) RETURN x.id, x.external_key, x.name, x.kind, x.company, x.role, "
            "x.location, x.source, x.verified, x.notes, x.updated ORDER BY x.id"
        ):
            pid = {"pid": r[0]}
            uid = {"uid": self.user_id, "pid": r[0]}
            link = self._rows(
                "MATCH (:PersonaNode {id: $uid})-[k:KNOWS]->(:Person {id: $pid}) "
                "RETURN k.relation, k.strength, k.since", uid)
            rel, strength, since = link[0] if link else (None, None, None)
            at = self._rows("MATCH (:Person {id: $pid})-[:PERSON_AT]->(co:Company) RETURN co.name", pid)
            reports = self._rows(
                "MATCH (:PersonaNode {id: $uid})-[:REPORTS_TO]->(x:Person {id: $pid}) RETURN x.id", uid)
            people.append(PersonIn(
                id=r[0], external_key=r[1], name=r[2], kind=r[3] or "other", company=r[4],
                role=r[5], location=r[6], source=r[7], verified=r[8], notes=r[9], updated=r[10],
                relation=rel, strength=strength, since=since, reports_to=bool(reports),
                company_name=at[0][0] if at else None,
                interactions=[
                    InteractionIn(id=i[0], date=i[1], channel=i[2], summary=i[3], outcome=i[4],
                                  source_ref=i[5])
                    for i in self._rows(
                        "MATCH (:Person {id: $pid})-[:HAD]->(i:Interaction) RETURN i.id, i.date, "
                        "i.channel, i.summary, i.outcome, i.source_ref ORDER BY i.date, i.id", pid)
                ],
                commitments=[
                    CommitmentIn(id=m[0], what=m[1], amount=m[2], due=m[3], status=m[4] or "unclear",
                                 source_ref=m[5], verified=m[6])
                    for m in self._rows(
                        "MATCH (:Person {id: $pid})-[:OWES]->(m:Commitment) RETURN m.id, m.what, "
                        "m.amount, m.due, m.status, m.source_ref, m.verified ORDER BY m.id", pid)
                ],
                claims=[
                    PersonClaimIn(id=k[0], claim=k[1], status=k[2], ceoavatar_claim_id=k[3],
                                  evidence_hash=k[4], source_ref=k[5], stale=bool(k[6]))
                    for k in self._rows(
                        "MATCH (:Person {id: $pid})-[:HOLDS_VIEW]->(k:PersonClaim) RETURN k.id, "
                        "k.claim, k.status, k.ceoavatar_claim_id, k.evidence_hash, k.source_ref, "
                        "k.stale ORDER BY k.id", pid)
                ],
                can_refer_role_ids=[
                    q[0] for q in self._rows(
                        "MATCH (:Person {id: $pid})-[:CAN_REFER]->(r:TargetRole) RETURN r.id "
                        "ORDER BY r.id", pid)
                ],
            ))
        return PeopleIn(people=people)

    # ── Reads ──────────────────────────────────────────────
    def fetch(self) -> PersonaOut:
        head = self.conn.execute(
            "MATCH (p:PersonaNode {id: $id}) "
            "RETURN p.full_name, p.headline, p.location, p.summary, p.updated_at",
            {"id": self.user_id},
        )
        row = head.get_next() if head.has_next() else None
        full_name, headline, loc, summary, updated_at = row if row else (None, None, None, None, datetime.now(timezone.utc))

        skills = [
            SkillIn(name=r[0], category=r[1], years=r[2])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HAS_SKILL]->(sk:Skill) "
                "RETURN sk.name, sk.category, sk.years ORDER BY sk.name"
            )
        ]
        experiences = [
            ExperienceIn(
                title=r[0],
                company=r[1],
                start_date=r[2],
                end_date=r[3],
                description=r[4],
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:WORKED_AT]->(e:Experience) "
                "RETURN e.title, e.company, e.start_date, e.end_date, e.description "
                "ORDER BY e.start_date DESC"
            )
        ]
        projects = [
            ProjectIn(
                name=r[0],
                url=r[1],
                description=r[2],
                impact=r[3],
                stars=r[4],
                primary_language=r[5],
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:BUILT]->(pr:Project) "
                "RETURN pr.name, pr.url, pr.description, pr.impact, pr.stars, pr.primary_language "
                "ORDER BY pr.stars DESC"
            )
        ]
        educations = [
            EducationIn(
                degree=r[0], institution=r[1], field=r[2], start_year=r[3], end_year=r[4]
            )
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:STUDIED_AT]->(e:Education) "
                "RETURN e.degree, e.institution, e.field, e.start_year, e.end_year"
            )
        ]
        extracurriculars = [
            ExtracurricularIn(activity=r[0], role=r[1], start_year=r[2], end_year=r[3])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:PARTICIPATED_IN]->(x:Extracurricular) "
                "RETURN x.activity, x.role, x.start_year, x.end_year"
            )
        ]
        certifications = [
            CertificationIn(name=r[0], issuer=r[1], year=r[2])
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HOLDS]->(c:Certification) "
                "RETURN c.name, c.issuer, c.year"
            )
        ]
        return PersonaOut(
            user_id=self.user_id,
            updated_at=updated_at or datetime.now(timezone.utc),
            full_name=full_name,
            headline=headline,
            location=loc,
            summary=summary,
            skills=skills,
            experiences=experiences,
            projects=projects,
            educations=educations,
            extracurriculars=extracurriculars,
            certifications=certifications,
        )

    def list_skill_names(self) -> list[str]:
        return [
            r[0]
            for r in self._all(
                "MATCH (p:PersonaNode {id: $id})-[:HAS_SKILL]->(sk:Skill) "
                "RETURN sk.name ORDER BY sk.name"
            )
        ]

    def _all(self, cypher: str) -> list[list]:
        # Kuzu rejects parameters the query does not reference.
        return self._rows(cypher, {"id": self.user_id} if "$id" in cypher else {})

    def _rows(self, cypher: str, params: dict) -> list[list]:
        result = self.conn.execute(cypher, params)
        rows: list[list] = []
        while result.has_next():
            rows.append(result.get_next())
        return rows
