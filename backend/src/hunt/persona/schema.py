"""Kuzu DDL for the persona graph.

Each statement is executed once when a new per-user database file is created.
Schema is intentionally normalized to enable rich Cypher queries (e.g.
"skills used in projects that match X") without joins-by-string.
"""

SCHEMA_DDL = [
    # Node tables
    """CREATE NODE TABLE IF NOT EXISTS PersonaNode(
        id STRING PRIMARY KEY,
        user_id STRING,
        full_name STRING,
        headline STRING,
        location STRING,
        summary STRING,
        updated_at TIMESTAMP
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Skill(
        name STRING PRIMARY KEY,
        category STRING,
        years DOUBLE
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Experience(
        id STRING PRIMARY KEY,
        title STRING,
        company STRING,
        start_date STRING,
        end_date STRING,
        description STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Project(
        id STRING PRIMARY KEY,
        name STRING,
        url STRING,
        description STRING,
        impact STRING,
        stars INT64,
        primary_language STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Education(
        id STRING PRIMARY KEY,
        degree STRING,
        institution STRING,
        field STRING,
        start_year INT64,
        end_year INT64
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Extracurricular(
        id STRING PRIMARY KEY,
        activity STRING,
        role STRING,
        start_year INT64,
        end_year INT64
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Certification(
        id STRING PRIMARY KEY,
        name STRING,
        issuer STRING,
        year INT64
    )""",
    # Relationship tables
    """CREATE REL TABLE IF NOT EXISTS HAS_SKILL(FROM PersonaNode TO Skill, weight DOUBLE)""",
    """CREATE REL TABLE IF NOT EXISTS WORKED_AT(FROM PersonaNode TO Experience)""",
    """CREATE REL TABLE IF NOT EXISTS BUILT(FROM PersonaNode TO Project)""",
    """CREATE REL TABLE IF NOT EXISTS STUDIED_AT(FROM PersonaNode TO Education)""",
    """CREATE REL TABLE IF NOT EXISTS PARTICIPATED_IN(FROM PersonaNode TO Extracurricular)""",
    """CREATE REL TABLE IF NOT EXISTS HOLDS(FROM PersonaNode TO Certification)""",
    """CREATE REL TABLE IF NOT EXISTS USED_IN(FROM Skill TO Project, evidence STRING)""",
    """CREATE REL TABLE IF NOT EXISTS DEMONSTRATED_AT(FROM Skill TO Experience, evidence STRING)""",
    # Career layer: targets, comp, evidence, gaps, prep. Kept off HAS_SKILL/BUILT so it never
    # feeds the resume persona that fetch() returns to the tailor.
    """CREATE NODE TABLE IF NOT EXISTS Company(
        name STRING PRIMARY KEY,
        tier STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS TargetRole(
        id STRING PRIMARY KEY,
        title STRING,
        level STRING,
        location STRING,
        url STRING,
        ctc_min DOUBLE,
        ctc_max DOUBLE,
        base_min DOUBLE,
        base_max DOUBLE,
        comp_confidence STRING,
        fit STRING,
        priority INT64,
        notes STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Evidence(
        id STRING PRIMARY KEY,
        kind STRING,
        subject STRING,
        locator STRING,
        verified STRING,
        date STRING,
        note STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Gap(
        id STRING PRIMARY KEY,
        name STRING,
        statement STRING,
        severity STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS PrepItem(
        id STRING PRIMARY KEY,
        name STRING,
        kind STRING,
        status STRING,
        eta STRING,
        note STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS CompFact(
        id STRING PRIMARY KEY,
        currency STRING,
        current_ctc DOUBLE,
        in_hand DOUBLE,
        target_ctc_min DOUBLE,
        note STRING
    )""",
    """CREATE REL TABLE IF NOT EXISTS TARGETS(FROM PersonaNode TO TargetRole)""",
    """CREATE REL TABLE IF NOT EXISTS AT_COMPANY(FROM TargetRole TO Company)""",
    """CREATE REL TABLE IF NOT EXISTS REQUIRES(FROM TargetRole TO Skill, importance STRING)""",
    """CREATE REL TABLE IF NOT EXISTS SKILL_EVIDENCED_BY(FROM Skill TO Evidence)""",
    """CREATE REL TABLE IF NOT EXISTS PROJECT_EVIDENCED_BY(FROM Project TO Evidence)""",
    """CREATE REL TABLE IF NOT EXISTS HAS_GAP(FROM PersonaNode TO Gap)""",
    """CREATE REL TABLE IF NOT EXISTS BLOCKS(FROM Gap TO TargetRole)""",
    """CREATE REL TABLE IF NOT EXISTS CLOSES(FROM PrepItem TO Gap)""",
    """CREATE REL TABLE IF NOT EXISTS EARNS(FROM PersonaNode TO CompFact)""",
    # People layer: who the user knows, what was said/promised, who can refer. Merge-only (never
    # in PersonaRepo._CAREER_TABLES), so replace_career can never delete a person or a promise.
    """CREATE NODE TABLE IF NOT EXISTS Person(
        id STRING PRIMARY KEY,
        external_key STRING,
        name STRING,
        kind STRING,
        company STRING,
        role STRING,
        location STRING,
        source STRING,
        verified STRING,
        notes STRING,
        updated STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Interaction(
        id STRING PRIMARY KEY,
        date STRING,
        channel STRING,
        summary STRING,
        outcome STRING,
        source_ref STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS Commitment(
        id STRING PRIMARY KEY,
        what STRING,
        amount STRING,
        due STRING,
        status STRING,
        source_ref STRING,
        verified STRING
    )""",
    """CREATE NODE TABLE IF NOT EXISTS PersonClaim(
        id STRING PRIMARY KEY,
        claim STRING,
        status STRING,
        ceoavatar_claim_id STRING,
        evidence_hash STRING,
        source_ref STRING,
        stale BOOLEAN
    )""",
    """CREATE REL TABLE IF NOT EXISTS KNOWS(FROM PersonaNode TO Person, relation STRING, strength STRING, since STRING)""",
    """CREATE REL TABLE IF NOT EXISTS REPORTS_TO(FROM PersonaNode TO Person)""",
    """CREATE REL TABLE IF NOT EXISTS PERSON_AT(FROM Person TO Company)""",
    """CREATE REL TABLE IF NOT EXISTS HAD(FROM Person TO Interaction)""",
    """CREATE REL TABLE IF NOT EXISTS OWES(FROM Person TO Commitment)""",
    """CREATE REL TABLE IF NOT EXISTS CAN_REFER(FROM Person TO TargetRole)""",
    """CREATE REL TABLE IF NOT EXISTS HOLDS_VIEW(FROM Person TO PersonClaim)""",
]
