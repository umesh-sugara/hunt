"""Enrich Umesh's persona with Vidysea + AIOS + HUNT entries.

The persona system in HUNT today ingests via three endpoints:
  - POST /persona/ingest/resume   (file upload)
  - POST /persona/ingest/github   (github username)
  - POST /persona/ingest/linkedin (LinkedIn export JSON)

There's no "merge/append" endpoint, so this script generates a
LinkedIn-export-shaped JSON and either:
  (a) prints it to stdout (default) for you to inspect / merge manually
  (b) POSTs to /persona/ingest/linkedin if --send is passed (will REPLACE
      the existing persona — only do this if you're starting fresh)

Usage:
    cd backend
    python scripts/enrich_persona.py                 # print JSON
    python scripts/enrich_persona.py --send \
        --base-url http://localhost:8005 \
        --email you@example.com --password yourpass
"""
from __future__ import annotations

import argparse
import json
import sys

import httpx


PERSONA_EXPORT = {
    "profile": {
        "firstName": "Umesh",
        "lastName": "Sugara",
        "headline": "AI Engineer specializing in agentic systems · Vidysea",
        "location": "India",
        "summary": (
            "AI Engineer with 3+ years building production-grade agentic AI "
            "systems. Currently at Vidysea, designing and shipping multi-agent "
            "extraction pipelines (V3.3 country dedup, 46 portals across 4 "
            "countries), a self-healing 59K-entry career knowledge base, and "
            "real-time voice AI counseling. Previously delivered $1M in cost "
            "savings at Google through agentic automation."
        ),
    },
    "skills": [
        "Python", "FastAPI", "LangChain", "LangGraph", "CrewAI", "Claude Code SDK",
        "RAG", "Vectorless RAG", "Multi-agent systems", "LLM fine-tuning (LoRA, QLoRA)",
        "Hugging Face", "PyTorch", "TensorFlow",
        "Pinecone", "ChromaDB", "FAISS",
        "MongoDB", "DynamoDB", "PostgreSQL", "Redis", "Kuzu",
        "Docker", "Kubernetes", "MLflow", "Airflow",
        "AWS", "GCP", "Azure",
        "Playwright", "Selenium",
    ],
    "experience": [
        {
            "title": "AI Engineer",
            "company": "Vidysea",
            "startDate": "2025-08",
            "endDate": None,
            "description": (
                "Designed and ships V3.3 multi-agent country-dedup extraction "
                "pipeline (USA / Japan / GBR / NZL, 46 portals, schema-conformance "
                "+ citation-grounded outputs). Architected vectorless RAG over "
                "59K career documents powering Pathlynks student-counseling "
                "chatbot. Built real-time voice AI counseling system. Authored "
                "personal AIOS (107 brain pages + 19 Claude skills) used daily "
                "for all engineering work."
            ),
        },
        {
            "title": "Software Engineer (on-site)",
            "company": "Google",
            "startDate": "2024-01",
            "endDate": "2025-07",
            "description": (
                "Led language-localization automation initiative delivering "
                "$1M in measurable cost savings via agentic workflows. "
                "Recognized as Best Employee Jan 2025."
            ),
        },
        {
            "title": "Software Engineer",
            "company": "Paytm",
            "startDate": "2022-09",
            "endDate": "2023-12",
            "description": (
                "Engineered fraud-detection automation systems improving "
                "operational efficiency 300%. Best Employee 2023."
            ),
        },
        {
            "title": "Software Engineer",
            "company": "Idcube",
            "startDate": "2022-06",
            "endDate": "2022-09",
            "description": "Recommendation engines + workspace computer-vision tools.",
        },
    ],
    "projects": [
        {
            "name": "Vidysea AIOS + /brain",
            "url": "https://github.com/umeshsugara/ai-os",
            "description": (
                "Personal Agentic Operating System on top of Claude Code — "
                "107 curated concept pages routed via INDEX.md, 19 custom "
                "skills shared via Windows symlinks, deterministic knowledge "
                "router that consults curated brain BEFORE training-data "
                "fallback. Prevents hallucinated answers on LangGraph, RAG, "
                "and multi-agent patterns."
            ),
            "primaryLanguage": "Markdown / Python",
        },
        {
            "name": "HUNT — autonomous job-hunt platform",
            "url": "https://github.com/umeshsugara/hunt",
            "description": (
                "End-to-end agentic platform: persona graph (Kuzu) + multi-board "
                "discovery + tailor+critic (Claude) + tier-routed auto-submit "
                "across 5 platforms (LinkedIn / Naukri / Indeed / Wellfound / "
                "Foundit) with safety rails (per-platform rate limits, IST-aware "
                "active hours, dual kill-switch, banned-phrase guard, top-50 "
                "blacklist) + live cockpit (SSE event stream)."
            ),
            "primaryLanguage": "Python / Next.js",
        },
        {
            "name": "V3.3 Country Dedup Pipeline (Vidysea)",
            "description": (
                "Multi-agent extraction pipeline for university + program data "
                "across USA / Japan / GBR / NZL. PageIndex + LLM hybrid, "
                "schema-conformance loop, citation-grounded outputs. 46 portals "
                "ingested with self-healing schema drift detection."
            ),
            "primaryLanguage": "Python",
        },
        {
            "name": "Pathlynks Voice AI (Vidysea)",
            "description": (
                "Real-time voice career counseling for grade 6-12 students. "
                "Future-self chat + Ikigai-interview personas via Gemini, "
                "persona graph derived from onboarding + in-app choices."
            ),
            "primaryLanguage": "Python / Next.js",
        },
        {
            "name": "Career Library 59K KB (Vidysea)",
            "description": (
                "Self-healing knowledge base of 59,000 career entries with "
                "semantic dedup. Powers RAG retrieval for chatbot + "
                "recommendation systems."
            ),
            "primaryLanguage": "Python",
        },
    ],
    "education": [
        {
            "degree": "B.Sc. Computer Science (Honors)",
            "institution": "University of Delhi",
            "field": "Computer Science",
            "startYear": 2019,
            "endYear": 2022,
        },
        {
            "degree": "12th PCM",
            "institution": "Jawahar Navodaya Vidyalaya",
            "field": "Physics, Chemistry, Mathematics",
        },
    ],
    "certifications": [],
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="POST to /persona/ingest/linkedin")
    parser.add_argument("--base-url", default="http://localhost:8005")
    parser.add_argument("--email")
    parser.add_argument("--password")
    args = parser.parse_args()

    if not args.send:
        print(json.dumps(PERSONA_EXPORT, indent=2))
        return

    if not (args.email and args.password):
        print("--send requires --email and --password", file=sys.stderr)
        sys.exit(2)

    with httpx.Client(base_url=args.base_url) as c:
        login = c.post("/auth/login", json={"email": args.email, "password": args.password})
        if login.status_code != 200:
            signup = c.post("/auth/signup", json={"email": args.email, "password": args.password})
            signup.raise_for_status()
            cookies = signup.cookies
        else:
            cookies = login.cookies

        resp = c.post(
            "/persona/ingest/linkedin",
            json={"raw": PERSONA_EXPORT},
            cookies=cookies,
        )
        resp.raise_for_status()
        print(f"✓ Persona enriched. {len(PERSONA_EXPORT['projects'])} projects, "
              f"{len(PERSONA_EXPORT['experience'])} experiences ingested.")


if __name__ == "__main__":
    main()
