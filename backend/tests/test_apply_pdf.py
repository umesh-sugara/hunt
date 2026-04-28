import os
from pathlib import Path

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.apply.models import ResumeBlock, TailoredResume
from hunt.apply.pdf import render_resume_pdf


def test_render_resume_writes_pdf_file(tmp_path):
    resume = TailoredResume(
        full_name="Alice Example",
        headline="Backend Engineer",
        contact_line="alice@example.com",
        summary="Engineer with 8 years of Python experience.",
        blocks=[
            ResumeBlock(heading="Experience", bullets=["Built APIs at Acme", "Led migration"]),
            ResumeBlock(heading="Skills", bullets=["Python, PostgreSQL, FastAPI"]),
        ],
    )
    out = tmp_path / "alice.pdf"
    render_resume_pdf(resume, out)
    assert out.exists()
    assert out.stat().st_size > 1000  # non-empty PDF
    assert out.read_bytes().startswith(b"%PDF")
