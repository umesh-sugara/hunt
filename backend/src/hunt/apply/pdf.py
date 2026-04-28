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

from hunt.apply.models import TailoredResume


def render_resume_pdf(resume: TailoredResume, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{resume.full_name} - Resume",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Name", parent=styles["Title"], fontName="Times-Roman", fontSize=22, leading=26, spaceAfter=2))
    styles.add(ParagraphStyle(name="Headline", parent=styles["Normal"], fontName="Times-Italic", fontSize=12, textColor="#555555", spaceAfter=12))
    styles.add(ParagraphStyle(name="ContactLine", parent=styles["Normal"], fontName="Times-Roman", fontSize=10, textColor="#666666", spaceAfter=14))
    styles.add(ParagraphStyle(name="Heading", parent=styles["Heading2"], fontName="Times-Bold", fontSize=12, textColor="#222222", spaceBefore=10, spaceAfter=4))
    styles.add(ParagraphStyle(name="Body", parent=styles["BodyText"], fontName="Times-Roman", fontSize=10.5, leading=14))
    styles.add(ParagraphStyle(name="ResumeBullet", parent=styles["Body"], leftIndent=14, bulletIndent=4, spaceBefore=2))

    story = []
    story.append(Paragraph(resume.full_name, styles["Name"]))
    if resume.headline:
        story.append(Paragraph(resume.headline, styles["Headline"]))
    if resume.contact_line:
        story.append(Paragraph(resume.contact_line, styles["ContactLine"]))

    if resume.summary:
        story.append(Paragraph("Summary", styles["Heading"]))
        story.append(Paragraph(resume.summary, styles["Body"]))
        story.append(Spacer(1, 4))

    for block in resume.blocks:
        story.append(Paragraph(block.heading, styles["Heading"]))
        if block.body:
            story.append(Paragraph(block.body, styles["Body"]))
        for b in block.bullets:
            story.append(Paragraph(f"• {b}", styles["ResumeBullet"]))

    doc.build(story)
