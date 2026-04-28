import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-key-for-tests")

from hunt.ingest import resume


def test_parse_text_returns_persona_in():
    text = open("tests/fixtures/sample_resume.txt").read()

    fake_llm_output = {
        "full_name": "Alice Example",
        "headline": "Staff Engineer",
        "location": "San Francisco",
        "summary": None,
        "skills": [{"name": "Python"}, {"name": "Rust"}, {"name": "Kubernetes"}],
        "experiences": [
            {
                "title": "Staff Engineer",
                "company": "Acme Corp",
                "start_date": "2021",
                "end_date": "Present",
                "skills": ["Python", "Kubernetes"],
            }
        ],
        "projects": [{"name": "hunt", "url": "https://github.com/x/hunt"}],
        "educations": [
            {"degree": "BS", "institution": "MIT", "field": "Computer Science", "start_year": 2014, "end_year": 2018}
        ],
        "extracurriculars": [],
        "certifications": [],
    }

    with patch("hunt.ingest.resume.extract_json", new=AsyncMock(return_value=fake_llm_output)):
        import asyncio

        persona = asyncio.run(resume.parse_text(text))

    assert persona.full_name == "Alice Example"
    assert {s.name for s in persona.skills} == {"Python", "Rust", "Kubernetes"}
    assert persona.experiences[0].company == "Acme Corp"
    assert persona.educations[0].institution == "MIT"


def test_extract_text_from_pdf_bytes_handles_text_pdf(tmp_path):
    # Build a minimal PDF with pypdf-friendly content
    from pypdf import PdfWriter

    pdf_path = tmp_path / "tiny.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    with open(pdf_path, "wb") as f:
        writer.write(f)

    extracted = resume.extract_text_from_pdf(pdf_path.read_bytes())
    assert isinstance(extracted, str)
