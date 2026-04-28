from datetime import datetime, timezone
from uuid import uuid4

from hunt.persona.db import get_connection
from hunt.persona.models import (
    CertificationIn,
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
        result = self.conn.execute(cypher, {"id": self.user_id})
        rows: list[list] = []
        while result.has_next():
            rows.append(result.get_next())
        return rows
