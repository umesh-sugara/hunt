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


import pytest

@pytest.mark.asyncio
async def test_packet_pdfs_are_separate_immutable_and_ignore_legacy(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch
    from beanie import PydanticObjectId
    from pypdf import PdfReader
    from hunt.apply.pdf import ensure_resume_pdf, resume_pdf_path
    monkeypatch.chdir(tmp_path)
    first = SimpleNamespace(id=PydanticObjectId(), user_id="owner", job_id="job", pdf_path="data/resumes/owner/job.pdf", save=AsyncMock(), resume=TailoredResume(full_name="First Candidate", headline="Engineer", summary="First version", blocks=[]))
    second = SimpleNamespace(**{**vars(first), "id":PydanticObjectId(), "save":AsyncMock(), "resume":TailoredResume(full_name="Second Candidate", headline="Engineer", summary="Second version", blocks=[])})
    p1 = await ensure_resume_pdf(first)
    original = p1.read_bytes()
    p2 = await ensure_resume_pdf(second)
    assert p1 != p2 and p1.read_bytes() == original
    assert "First Candidate" in PdfReader(p1).pages[0].extract_text()
    assert "Second Candidate" in PdfReader(p2).pages[0].extract_text()
    with patch("hunt.apply.pdf.render_resume_pdf") as renderer:
        assert await ensure_resume_pdf(first) == p1
        renderer.assert_not_called()
    assert first.pdf_path == str(p1)
    assert resume_pdf_path("owner", "job") == Path("data/resumes/owner/job.pdf")
    first.id = None
    with pytest.raises(ValueError, match="persisted_artifact_required"):
        await ensure_resume_pdf(first)


def test_long_resume_is_fitted_to_one_page(tmp_path):
    from pypdf import PdfReader
    bullet = "Built and operated a production retrieval pipeline serving thousands of daily users with evals and tracing"
    resume = TailoredResume(
        full_name="Alice Example", headline="AI Engineer", contact_line="alice@example.com",
        summary="Engineer with Python, LLM and data pipeline experience. " * 4,
        blocks=[ResumeBlock(heading=f"Role {i}", bullets=[bullet] * 9) for i in range(4)],
    )
    out = tmp_path / "long.pdf"
    assert render_resume_pdf(resume, out) == 1
    assert len(PdfReader(str(out)).pages) == 1
    assert len(resume.blocks[0].bullets) == 9   # the caller's resume is never mutated
