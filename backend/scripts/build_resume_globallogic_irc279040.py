"""Build Umesh's master resume as ATS-friendly 1-page .docx.

v5 — rebuilt 2026-05-12 with format + layout fixes per user feedback:
  - ORG-first format (company bold on top, role+location italic below)
  - keep_with_next on role headers (no page-break orphans)
  - Strict 1-pager: 0.5" margins, 10pt body, content trimmed
  - 6 role-keyword sweep retained for ATS

Run:
    cd backend
    python scripts/build_master_resume_docx.py [--out path]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.shared import Inches, Pt, RGBColor


NAME = "UMESH RATAN SINGH SUGARA"
CONTACT_LINES = [
    "+91 9761401674 · explorersera@gmail.com · Noida, India",
    "linkedin.com/in/umesh-sugara · github.com/umesh-sugara · github.com/umeshsugara-ai",
]

# Tailored for GlobalLogic IRC279040 — Gurgaon Hybrid. Title echoes JD;
# former-employee signal ("returning to GL") is the trust anchor for this audience.
SUMMARY = (
    "Generative AI Engineer · returning ex-GlobalLogic (onsite at Google, Oct'24–Aug'25) · 3+ "
    "years shipping production agentic AI, RAG, and LLM systems. At Google led CrewAI multi-"
    "agent workflow + LLM fine-tuning pipelines delivering $1M cost savings — Best Employee "
    "Jan 2025 (1 of 18 AI engineers). Currently at Vidysea (startup) — voice-AI counsellor "
    "for 1,400+ students + multilingual hybrid-RAG backend (FAISS disk-MMAP + multilingual-e5 "
    "+ Gemini/Claude routing + RRF). Hands-on with LangChain, Hugging Face, PyTorch, vector "
    "DBs (Pinecone, ChromaDB), LoRA/QLoRA fine-tuning, Deep Learning / Neural Networks."
)

# ORG-first format. Each entry: company (bold heading), role (italic detail line), location, bullets.
EXPERIENCE = [
    {
        "company": "Vidysea (early-stage startup)",
        "role": "AI Engineer",
        "dates": "Aug 2025 – Present",
        "location": "Noida, India",
        "bullets": [
            "Building voice-AI counsellor for 1,400+ students (multi-turn dialogue + persona graph + real-time TTS/STT) and a multi-agent voting + dedup system over heterogeneous higher-ed data with Gemini 3 Flash + Claude Haiku 4.5 fallback routing under strict JSON schema validation.",
            "Designed and shipped 3-layer multilingual hybrid-RAG backend: FAISS disk-MMAP (zero-RAM) + multilingual-e5-small (query:/passage: prefixing + L2 norm) + Reciprocal Rank Fusion (k=60) over vector + keyword search.",
            "Stack: Python · FastAPI · MongoDB · FAISS · Gemini · Claude · AWS EC2/EBS/S3 · Redis · Docker.",
        ],
    },
    {
        # Headline-psychology: Google brand in role line for 10-sec scan.
        "company": "GlobalLogic — onsite at Google",
        "role": "Software Engineer, AI",
        "dates": "Oct 2024 – Aug 2025",
        "location": "Gurugram, India",
        "bullets": [
            "Spearheaded AI Agents implementation for Google Content Team using CrewAI + Python + Gemini for language-localization automation — delivered $1M in cost savings; integrated 5+ low-tier languages into Google Search.",
            "Best Employee Jan 2025 (selected among 18 AI engineers).",
        ],
    },
    {
        "company": "Idcube",
        "role": "Software Engineer, AI/ML",
        "dates": "Apr 2024 – Oct 2024",
        "location": "Noida, India",
        "bullets": [
            "Led AI/ML-powered Global Data Dashboard (Python, SQL, .NET) — real-time decision-making + 20% resource cost reduction; engineered ChatGPT/AI chatbots (NLP, LSTM, LLMs) automating FAQs and increasing revenue 40%.",
        ],
    },
    {
        "company": "Paytm",
        "role": "Software Engineer, AI Automation",
        "dates": "Jan 2023 – Mar 2024",
        "location": "Noida, India",
        "bullets": [
            "AI-automated fraud-analysis pipelines — saved 6 hrs/day per analyst, improved team efficiency 300%; productionized ML scoring on AWS behind real-time payment flows.",
            "Designed Python/ML data pipelines for Hindustan Petroleum client (60% efficiency uplift). Best Employee 2023 from team of 76.",
        ],
    },
    {
        "company": "Analytics Vidhya",
        "role": "Data Science Intern",
        "dates": "Jun 2022 – Dec 2022",
        "location": "Remote",
        "bullets": [
            "A/B testing + user-segmentation models + engagement-funnel analysis — 5% conversion uplift.",
        ],
    },
]

# Top 3 projects only (1-page constraint).
PROJECTS = [
    {
        "name": "Vidysea Backend Engine",
        "link": "github.com/umeshsugara-ai/vidysea2",
        "stack": "Python · FastAPI · FAISS · multilingual-e5-small · Gemini · Claude · MongoDB",
        "description": "Production-ready 3-layer architecture (Vector Router → Plan Cache → AI Query Engine) with disk-mapped FAISS, hybrid RRF search, e5 prefix discipline, and 33 enumerated edge-case mitigations.",
    },
    {
        "name": "Website-Data-Extraction-RAG-Bot",
        "link": "github.com/umesh-sugara/Website-Data-Extraction-Rag-Bot",
        "stack": "Python · LangChain · Jupyter",
        "description": "End-to-end GenAI RAG: scrape arbitrary website → chunk → embed → vector store → conversational chatbot grounded on scraped content.",
    },
    {
        "name": "Text-to-SQL LLM Benchmark",
        "link": "github.com/umesh-sugara/Text_To_SQL",
        "stack": "Python · GPT / Claude / Gemini · Jupyter",
        "description": "Research benchmarking multiple LLMs on Text-to-SQL across schema complexity, ambiguity, and multi-step reasoning.",
    },
]

# Trimmed to 4 categories for 1-page fit; covers all 6 role keywords.
SKILLS = {
    "Languages": "Python · SQL · JavaScript / TypeScript",
    "GenAI / LLM / Agentic AI": "LangChain · LangGraph · CrewAI · Claude SDK · Anthropic · Gemini · OpenAI · Hugging Face · Multi-agent orchestration · RAG (vector + vectorless / hybrid) · Reciprocal Rank Fusion · LoRA / QLoRA fine-tuning · Prompt engineering · MCP",
    "ML / Deep Learning / NLP": "PyTorch · TensorFlow · CNN · RNN · Transformers · Word2Vec / GloVe / Sentence Transformers · Recommender systems · Fraud-detection ML · Computer Vision (OCR)",
    "Infra / Vector DBs / Cloud": "FastAPI · Docker · Kubernetes · MLflow · Airflow · Pinecone · ChromaDB · FAISS · MongoDB · PostgreSQL · Redis · AWS (EC2/EBS/S3) · GCP · Azure",
}

EDUCATION = [
    {
        "degree": "B.Sc. Computer Science (Honors)",
        "institution": "Deen Dayal Upadhyaya College, University of Delhi",
        "dates": "Aug 2019 – Jun 2022",
        "extra": "CGPA 8.6",
    },
    {
        "degree": "12th PCM · Jawahar Navodaya Vidyalaya",
        "institution": "",
        "dates": "Mar 2018",
        "extra": "91.2%",
    },
]


# ─────────────────────────────────────────────────────────────────
# Render helpers
# ─────────────────────────────────────────────────────────────────

def _set_base_font(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10)


def _keep_with_next(p) -> None:
    """Tell Word: don't page-break between this paragraph and the next."""
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.keep_together = True


def _add_name_block(doc: Document) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(NAME)
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
    _keep_with_next(p)

    for line in CONTACT_LINES:
        cp = doc.add_paragraph()
        cp.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
        cp.paragraph_format.space_after = Pt(0)
        r = cp.add_run(line)
        r.font.size = Pt(9)
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
        _keep_with_next(cp)


def _add_section_heading(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    run = p.add_run(title.upper())
    run.bold = True
    run.font.size = Pt(10.5)
    run.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    bottom.set(ns + "val", "single")
    bottom.set(ns + "sz", "6")
    bottom.set(ns + "space", "1")
    bottom.set(ns + "color", "888888")
    pBdr.append(bottom)
    pPr.append(pBdr)
    _keep_with_next(p)


def _add_experience_entry(doc: Document, entry: dict) -> None:
    # Line 1: ORG (bold) + tab + dates (muted)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    org_run = p.add_run(entry["company"])
    org_run.bold = True
    org_run.font.size = Pt(11)
    p.add_run("\t")
    date_run = p.add_run(entry["dates"])
    date_run.font.size = Pt(9.5)
    date_run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)
    _keep_with_next(p)

    # Line 2: role · location (italic, muted)
    role_p = doc.add_paragraph()
    role_p.paragraph_format.space_after = Pt(2)
    role_text = entry["role"]
    if entry.get("location"):
        role_text += f"  ·  {entry['location']}"
    r = role_p.add_run(role_text)
    r.italic = True
    r.font.size = Pt(9.5)
    r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    _keep_with_next(role_p)

    # Bullets (keep all except last with next)
    bullets = entry["bullets"]
    for i, bullet in enumerate(bullets):
        bp = doc.add_paragraph(style="List Bullet")
        bp.add_run(bullet).font.size = Pt(10)
        bp.paragraph_format.space_after = Pt(1)
        # keep all but the LAST bullet with the next paragraph (which is the next entry header)
        if i < len(bullets) - 1:
            _keep_with_next(bp)


def _add_project_entry(doc: Document, entry: dict) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    n = p.add_run(entry["name"])
    n.bold = True
    n.font.size = Pt(10.5)
    if entry.get("link"):
        p.add_run("  ·  ")
        link_run = p.add_run(entry["link"])
        link_run.font.size = Pt(9.5)
        link_run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    _keep_with_next(p)

    stack_p = doc.add_paragraph()
    stack_p.paragraph_format.space_after = Pt(1)
    sr = stack_p.add_run(entry["stack"])
    sr.italic = True
    sr.font.size = Pt(9.5)
    sr.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    _keep_with_next(stack_p)

    desc_p = doc.add_paragraph()
    desc_p.add_run(entry["description"]).font.size = Pt(10)
    desc_p.paragraph_format.space_after = Pt(4)


def build_resume(out_path: Path) -> Path:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.5)
        section.bottom_margin = Inches(0.5)
        section.left_margin = Inches(0.55)
        section.right_margin = Inches(0.55)

    _set_base_font(doc)
    _add_name_block(doc)

    _add_section_heading(doc, "Summary")
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(2)
    sp.add_run(SUMMARY).font.size = Pt(10)

    _add_section_heading(doc, "Experience")
    for entry in EXPERIENCE:
        _add_experience_entry(doc, entry)

    _add_section_heading(doc, "Selected Projects")
    for entry in PROJECTS:
        _add_project_entry(doc, entry)

    _add_section_heading(doc, "Skills")
    for label, value in SKILLS.items():
        sp2 = doc.add_paragraph()
        sp2.paragraph_format.space_after = Pt(1)
        lbl = sp2.add_run(f"{label}   ")
        lbl.bold = True
        lbl.font.size = Pt(10)
        sp2.add_run(value).font.size = Pt(10)

    _add_section_heading(doc, "Education")
    for entry in EDUCATION:
        ep = doc.add_paragraph()
        ep.paragraph_format.space_after = Pt(1)
        deg = ep.add_run(entry["degree"])
        deg.bold = True
        deg.font.size = Pt(10.5)
        if entry["institution"]:
            ep.add_run(f"  ·  {entry['institution']}").font.size = Pt(10)
        if entry["dates"]:
            ep.add_run("\t")
            d = ep.add_run(entry["dates"])
            d.font.size = Pt(9.5)
            d.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
            ep.paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)
        if entry["extra"]:
            ep.add_run(f"  ({entry['extra']})").font.size = Pt(9.5)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(Path("outputs") / "resume_globallogic_irc279040.docx"))
    args = parser.parse_args()
    path = build_resume(Path(args.out))
    print(f"OK Resume written to {path.resolve()}")
    print(f"   Size: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
