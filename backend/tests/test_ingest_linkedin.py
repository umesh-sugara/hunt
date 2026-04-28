import json
import os
from pathlib import Path

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.ingest import linkedin


def test_normalize_returns_persona_in():
    raw = json.loads(Path("tests/fixtures/sample_linkedin.json").read_text())
    p = linkedin.normalize(raw)
    assert p.full_name == "Alice Example"
    assert p.headline == "Staff Engineer"
    assert p.location == "San Francisco, CA"
    assert {s.name for s in p.skills} == {"Python", "Rust"}
    assert p.experiences[0].company == "Acme Corp"
    assert p.educations[0].institution == "MIT"
    assert p.certifications[0].name == "AWS SA"
