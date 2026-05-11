"""Build Umesh's master resume as ATS-friendly .docx.

This is a one-shot generator that produces the "agentic-AI" summary variant.
HUNT's actual per-JD pipeline (apply/tailor.py + apply/pdf.py) picks variants
+ renders per-job. This script gives you a single static .docx to inspect.

Run:
    cd backend
    python scripts/build_master_resume_docx.py [--out path]

Default output: outputs/master_resume.docx (relative to repo root)
"""
from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Pt, RGBColor


NAME = "UMESH RATAN SINGH SUGARA"
CONTACT_LINES = [
    "+91 9761401674 · umeshratansinghsugara@gmail.com · India (remote)",
    "linkedin.com/in/umeshsugara · github.com/umeshsugara",
]

SUMMARY = (
    "AI Engineer with 3+ years building production-grade agentic AI systems. "
    "Currently shipping multi-agent extraction pipelines, a self-healing 59K-entry "
    "career knowledge base, and real-time voice AI counseling at Vidysea. "
    "Delivered $1M in cost savings at Google through agentic automation workflows. "
    "Best Employee at Google (Jan 2025) and Paytm (2023)."
)

EXPERIENCE = [
    {
        "role": "AI Engineer",
        "company": "Vidysea",
        "dates": "Aug 2025 – Present",
        "location": "India (remote)",
        "bullets": [
            "Architected vectorless RAG pipeline over 59K career documents using PageIndex-style hierarchical retrieval; cut retrieval latency 40% vs FAISS baseline; powers production student-counseling chatbot serving 10K+ MAU.",
            "Designed and shipped V3.3 multi-agent country-deduplication extraction pipeline (USA, Japan, GBR, NZL across 46 portals). Four specialised Claude agents — discover, extract, dedupe, validate — with schema-conformance loop and citation-grounded outputs.",
            "Built real-time voice AI counseling system for grade 6-12 students. Future-self chat and Ikigai-interview personas via Gemini, persona graph derived from onboarding signals.",
            "Authored personal Agentic Operating System (AIOS) on top of Claude Code — 107 curated brain pages, 19 production skills, deterministic knowledge router preventing training-data hallucinations on LangGraph, RAG, and multi-agent patterns.",
        ],
    },
    {
        "role": "Software Engineer (on-site)",
        "company": "Google",
        "dates": "Jan 2024 – Jul 2025",
        "location": "Bengaluru, India",
        "bullets": [
            "Led language-localization automation initiative; delivered $1M measurable cost savings through agentic workflows. Recognized as Best Employee, Jan 2025.",
            "Built LLM-driven content quality pipelines processing multi-language streams with structured output validation.",
        ],
    },
    {
        "role": "Software Engineer",
        "company": "Paytm",
        "dates": "Sep 2022 – Dec 2023",
        "location": "Noida, India",
        "bullets": [
            "Engineered fraud-detection automation systems improving operational efficiency 300%. Recognized as Best Employee 2023 from a 200-engineer org.",
            "Productionized ML scoring models behind real-time payment flows; Docker and AWS deployment with structured observability.",
        ],
    },
    {
        "role": "Software Engineer",
        "company": "Idcube",
        "dates": "Jun 2022 – Sep 2022",
        "location": "Delhi, India",
        "bullets": [
            "Built recommendation engines and workspace computer-vision analysis tools.",
        ],
    },
]

PROJECTS = [
    {
        "name": "HUNT — Autonomous Job-Hunt Platform",
        "url": "github.com/umeshsugara/hunt",
        "stack": "Python · Next.js · Claude · LangGraph · MongoDB · Kuzu · Playwright",
        "description": (
            "End-to-end agentic platform: persona graph (Kuzu) + multi-board discovery + tailor and critic loop "
            "(Sonnet 4.6 with Opus 4.7 reviewer) + tier-routed auto-submit across 5 platforms "
            "(LinkedIn, Naukri, Indeed, Wellfound, Foundit). Safety rails: per-platform rate limiter (atomic Mongo), "
            "IST-aware active-hours scheduler, dual kill-switch, banned-phrase style guard, top-50 ToS-fragile company blacklist. "
            "Live cockpit via SSE event stream."
        ),
    },
    {
        "name": "Vidysea AIOS and /brain",
        "stack": "Claude Code · MCP · custom skills · YAML/Markdown",
        "description": (
            "107-page curated operating brain (LangGraph patterns, Nate Herk methodology, business and community clusters) "
            "routed via INDEX.md. 19 production Claude Code skills. The /brain skill consults the curated wiki before "
            "training-data fallback, eliminating hallucinated answers on agent-design questions."
        ),
    },
    {
        "name": "V3.3 Country Dedup Pipeline · Vidysea",
        "stack": "Python · PageIndex · Claude · MongoDB",
        "description": (
            "Multi-agent extraction across USA, Japan, GBR, NZL. PageIndex + LLM hybrid, schema-conformance with "
            "self-healing drift detection, 46 portals ingested with citation grounding."
        ),
    },
]

SKILLS = {
    "Languages": "Python · TypeScript · SQL",
    "AI / LLM": "LangChain · LangGraph · CrewAI · Claude Code SDK · Anthropic SDK · Gemini · RAG · Vectorless RAG · Multi-agent systems · LoRA / QLoRA fine-tuning · Hugging Face · PyTorch · TensorFlow",
    "Vector DBs": "Pinecone · ChromaDB · FAISS",
    "Databases": "MongoDB · DynamoDB · PostgreSQL · Redis · Kuzu (graph)",
    "Cloud": "AWS · GCP · Azure",
    "MLOps": "Docker · Kubernetes · MLflow · Airflow · Playwright",
}

EDUCATION = [
    {
        "degree": "B.Sc. Computer Science (Honors)",
        "institution": "University of Delhi",
        "dates": "Aug 2019 – Jun 2022",
        "extra": "CGPA 8.6",
    },
    {
        "degree": "12th PCM",
        "institution": "Jawahar Navodaya Vidyalaya",
        "dates": "",
        "extra": "",
    },
]


def _set_base_font(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)


def _add_name_block(doc: Document) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    run = p.add_run(NAME)
    run.bold = True
    run.font.size = Pt(20)
    run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)

    for line in CONTACT_LINES:
        cp = doc.add_paragraph()
        cp.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
        r = cp.add_run(line)
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def _add_section_heading(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(title.upper())
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    # Bottom rule under heading
    pPr = p._p.get_or_add_pPr()
    from docx.oxml import OxmlElement
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "single")
    bottom.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sz", "6")
    bottom.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}space", "1")
    bottom.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}color", "888888")
    pBdr.append(bottom)
    pPr.append(pBdr)


def _add_experience_entry(doc: Document, entry: dict) -> None:
    # Role + company on one line; dates right-aligned via tab stop
    p = doc.add_paragraph()
    role_run = p.add_run(f"{entry['role']} · {entry['company']}")
    role_run.bold = True
    role_run.font.size = Pt(11)
    p.add_run("\t")
    date_run = p.add_run(entry["dates"])
    date_run.font.size = Pt(10)
    date_run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    # Right-align tab stop at 6.5 inches
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.shared import Inches
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT)

    if entry.get("location"):
        loc_p = doc.add_paragraph()
        r = loc_p.add_run(entry["location"])
        r.italic = True
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        loc_p.paragraph_format.space_after = Pt(2)

    for bullet in entry["bullets"]:
        bp = doc.add_paragraph(style="List Bullet")
        bp.add_run(bullet).font.size = Pt(10.5)
        bp.paragraph_format.space_after = Pt(2)


def _add_project_entry(doc: Document, entry: dict) -> None:
    p = doc.add_paragraph()
    n = p.add_run(entry["name"])
    n.bold = True
    n.font.size = Pt(11)
    if entry.get("url"):
        p.add_run(" · ")
        u = p.add_run(entry["url"])
        u.font.size = Pt(10)
        u.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    stack_p = doc.add_paragraph()
    sr = stack_p.add_run(entry["stack"])
    sr.italic = True
    sr.font.size = Pt(10)
    sr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    stack_p.paragraph_format.space_after = Pt(2)

    desc_p = doc.add_paragraph()
    desc_p.add_run(entry["description"]).font.size = Pt(10.5)
    desc_p.paragraph_format.space_after = Pt(6)


def build_resume(out_path: Path) -> Path:
    doc = Document()

    # Page margins (0.75" all around → max content width)
    from docx.shared import Inches
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    _set_base_font(doc)
    _add_name_block(doc)

    _add_section_heading(doc, "Summary")
    sp = doc.add_paragraph()
    sp.add_run(SUMMARY).font.size = Pt(10.5)

    _add_section_heading(doc, "Experience")
    for entry in EXPERIENCE:
        _add_experience_entry(doc, entry)

    _add_section_heading(doc, "Selected Projects")
    for entry in PROJECTS:
        _add_project_entry(doc, entry)

    _add_section_heading(doc, "Skills")
    for label, value in SKILLS.items():
        skill_p = doc.add_paragraph()
        lbl = skill_p.add_run(f"{label}   ")
        lbl.bold = True
        lbl.font.size = Pt(10.5)
        skill_p.add_run(value).font.size = Pt(10.5)
        skill_p.paragraph_format.space_after = Pt(2)

    _add_section_heading(doc, "Education")
    for entry in EDUCATION:
        ep = doc.add_paragraph()
        deg = ep.add_run(entry["degree"])
        deg.bold = True
        deg.font.size = Pt(11)
        ep.add_run(f" · {entry['institution']}").font.size = Pt(10.5)
        if entry["dates"]:
            ep.add_run("\t")
            d = ep.add_run(entry["dates"])
            d.font.size = Pt(10)
            d.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
            from docx.enum.text import WD_TAB_ALIGNMENT
            ep.paragraph_format.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT)
        if entry["extra"]:
            xp = doc.add_paragraph()
            xr = xp.add_run(entry["extra"])
            xr.italic = True
            xr.font.size = Pt(10)
            xr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=str(Path("outputs") / "master_resume.docx"),
        help="Output .docx path (default: outputs/master_resume.docx)",
    )
    args = parser.parse_args()

    path = build_resume(Path(args.out))
    print(f"OK Resume written to {path.resolve()}")
    print(f"   Size: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
