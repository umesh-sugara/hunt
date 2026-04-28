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
]
