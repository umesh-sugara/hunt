from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from hunt.apply.models import TailoredArtifact, TailoredResume
from hunt.logging import log


def resume_pdf_path(user_id: str, job_id: str, artifact_id: str | None = None) -> Path:
    directory = Path("data/resumes") / user_id
    if artifact_id is not None:
        return directory / job_id / f"{artifact_id}.pdf"
    return directory / f"{job_id}.pdf"


async def ensure_resume_pdf(artifact: TailoredArtifact) -> Path:
    """Materialize the persisted packet's PDF without overwriting other versions."""
    import tempfile

    if artifact.id is None:
        raise ValueError("persisted_artifact_required")
    pdf_path = resume_pdf_path(artifact.user_id, artifact.job_id, str(artifact.id))
    if not pdf_path.is_file():
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=pdf_path.parent, suffix=".pdf", delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            render_resume_pdf(artifact.resume, temporary_path)
            temporary_path.replace(pdf_path)
        finally:
            temporary_path.unlink(missing_ok=True)
    if artifact.pdf_path != str(pdf_path):
        artifact.pdf_path = str(pdf_path)
        await artifact.save()
    return pdf_path


def render_resume_pdf(resume: TailoredResume, out_path: Path) -> int:
    """Render the resume on one page if possible: shrink type a little, then drop trailing bullets of the
    longest blocks. Returns the final page count (warns when it still runs past one page)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for scale in (1.0, 0.93, 0.87):
        pages = _build_pdf(resume, out_path, scale)
        if pages == 1:
            return pages
    blocks = [list(block.bullets) for block in resume.blocks]
    while pages > 1:
        longest = max(range(len(blocks)), key=lambda i: len(blocks[i]), default=None)
        if longest is None or len(blocks[longest]) <= 2:
            break
        blocks[longest].pop()
        pages = _build_pdf(resume, out_path, 0.87, blocks)
    if pages > 1:
        log.warning("resume_pdf_exceeds_one_page", pages=pages, path=str(out_path))
    return pages


def _build_pdf(resume: TailoredResume, out_path: Path, scale: float, bullets: list[list[str]] | None = None) -> int:
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=LETTER,
        leftMargin=0.7 * inch * scale,
        rightMargin=0.7 * inch * scale,
        topMargin=0.6 * inch * scale,
        bottomMargin=0.6 * inch * scale,
        title=f"{resume.full_name} - Resume",
    )
    k = scale
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Name", parent=styles["Title"], fontName="Times-Roman", fontSize=22 * k, leading=26 * k, spaceAfter=2))
    styles.add(ParagraphStyle(name="Headline", parent=styles["Normal"], fontName="Times-Italic", fontSize=12 * k, textColor="#555555", spaceAfter=12 * k))
    styles.add(ParagraphStyle(name="ContactLine", parent=styles["Normal"], fontName="Times-Roman", fontSize=10 * k, textColor="#666666", spaceAfter=14 * k))
    styles.add(ParagraphStyle(name="Heading", parent=styles["Heading2"], fontName="Times-Bold", fontSize=12 * k, textColor="#222222", spaceBefore=10 * k, spaceAfter=4 * k))
    styles.add(ParagraphStyle(name="Body", parent=styles["BodyText"], fontName="Times-Roman", fontSize=10.5 * k, leading=14 * k))
    styles.add(ParagraphStyle(name="ResumeBullet", parent=styles["Body"], leftIndent=14, bulletIndent=4, spaceBefore=2 * k))

    story = []
    story.append(Paragraph(resume.full_name, styles["Name"]))
    if resume.headline:
        story.append(Paragraph(resume.headline, styles["Headline"]))
    if resume.contact_line:
        story.append(Paragraph(resume.contact_line, styles["ContactLine"]))

    if resume.summary:
        story.append(Paragraph("Summary", styles["Heading"]))
        story.append(Paragraph(resume.summary, styles["Body"]))
        story.append(Spacer(1, 4 * k))

    for index, block in enumerate(resume.blocks):
        story.append(Paragraph(block.heading, styles["Heading"]))
        if block.body:
            story.append(Paragraph(block.body, styles["Body"]))
        for b in (bullets[index] if bullets is not None else block.bullets):
            story.append(Paragraph(f"• {b}", styles["ResumeBullet"]))

    doc.build(story)
    return doc.page
