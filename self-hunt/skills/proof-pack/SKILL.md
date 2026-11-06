---
name: proof-pack
description: The facts Umesh can truthfully claim in a freelance proposal, each citing the line of his master resume it comes from. Read by selfhunt/proofpack.py; the keyword scorer and the proposer use nothing else.
---

# Proof pack

Every line under **Facts** is one claim a draft may make. `selfhunt/proofpack.py` loads them; `rank.py` takes its
scoring keywords from the `kw:` column; `proposer.py` quotes only these lines and the guard rejects anything else.

Source of truth: `D:/hunt/data/resume/master.yaml` (Umesh's own resume, read-only). The `master.yaml:L..` cell is the line
range that holds the claim, and the parenthesis is the YAML key path. A fact is true only while its cited lines still say
so; `tests/test_proposer.py` re-checks every number and capitalised term against those lines.

Left out on purpose: current and expected pay, notice period, legal name, phone, email and every other contact or
compensation field. Only add a fact after reading its cited resume line.

Line format (keep ` | ` out of the fact text): `- F<n> | <claim> | master.yaml:L<a>[-<b>] (<yaml key path>) | kw: <keyword>=<weight>, ... or kw: -`

## Facts

- F1 | I built a multi-LLM voting engine (5+ LLM agents) that ranks top-10 career paths per student and serves 10,000+ students across 30+ schools. | master.yaml:L32 (cv.sections.experience[0].highlights[0]) | kw: llm=15, agent=10
- F2 | I designed a self-healing library of 59K careers from 200K raw entries, using sentence-transformer embedding dedup that catches semantic duplicates fuzzy matching misses. | master.yaml:L33 (cv.sections.experience[0].highlights[1]) | kw: -
- F3 | I engineered real-time voice AI counsellors (WebSockets, Gemini Live audio) and a multi-persona chat platform with long-term memory. | master.yaml:L34 (cv.sections.experience[0].highlights[2]) | kw: chatbot=15, ai=5
- F4 | I built a data platform that used Claude Code sub-agent extraction across 150-200 sources, deduplicated 100K universities to 55K and 900K programmes to 330K records, and added hybrid-RAG search (dense + keyword via Reciprocal Rank Fusion, FAISS). | master.yaml:L35 (cv.sections.experience[0].highlights[3]) | kw: rag=15, claude=10, scraping=15, scraper=15, scrape=15
- F5 | I authored two TypeScript MCP servers and LangGraph pipelines with human-in-the-loop review gates and checkpointed state. | master.yaml:L36 (cv.sections.experience[0].highlights[4]) | kw: mcp=10, langgraph=15, pipeline=5
- F6 | I delivered USD 1M in annual savings for the Google Content Team by leading CrewAI multi-agent workflows (Python, Gemini, RAG) that cut localization time by 80 percent. | master.yaml:L43 (cv.sections.experience[1].highlights[0]) | kw: crewai=15, agent=10, automation=10, workflow=10, python=10, rag=15
- F7 | I built GPT- and LSTM-based support chatbots with retrieval, cutting resolution time by ~5 minutes per ticket. | master.yaml:L51 (cv.sections.experience[2].highlights[0]) | kw: chatbot=15, llm=15
- F8 | I led a real-time data dashboard (Python, SQL, .NET) rendering in under 0.5 seconds and cut resource and server costs by 20 percent each. | master.yaml:L52 (cv.sections.experience[2].highlights[1]) | kw: python=10
- F9 | I built AI-automated fraud analysis (LLMs, ML classifiers, Selenium) that cut case time from 40 to 10 minutes, saving 6 hours per analyst per day. | master.yaml:L59 (cv.sections.experience[3].highlights[0]) | kw: automation=10, llm=15, ai=5
- F10 | I designed ML data pipelines for Hindustan Petroleum, raising reporting automation by 60 percent. | master.yaml:L60 (cv.sections.experience[3].highlights[1]) | kw: data pipeline=15, pipeline=5, automation=10
- F11 | I built HUNT, a multi-agent pipeline (FastAPI, MongoDB, Kuzu, Playwright) that discovers, ranks, tailors and submits applications, with an LLM-as-judge critic gating every tailored resume and 96/96 tests passing. | master.yaml:L69-72 (cv.sections.projects[0]) | kw: agent=10, fastapi=10, mongodb=10, playwright=10, pipeline=5, llm=15
- F12 | I shipped WhisperFlow, a public Windows voice-dictation installer (v1.0.6) with 5 pluggable speech engines, on-device faster-whisper and 38 unit tests. | master.yaml:L73-76 (cv.sections.projects[1]) | kw: -
- F13 | I built ProspectForge, a LangGraph agent pipeline (hunter, qualifier, site generator, sender, tracker) that drafts outreach DMs behind a human-approval gate. | master.yaml:L77-80 (cv.sections.projects[2]) | kw: langgraph=15, agent=10, pipeline=5, automation=10
- F14 | I work with LangGraph, CrewAI, LangChain, multi-agent orchestration, Model Context Protocol (MCP), RAG, Anthropic SDK (tool use), Gemini, OpenAI, Claude Code and n8n. | master.yaml:L83 (cv.sections.skills[0].details) | kw: n8n=20, langgraph=15, crewai=15, langchain=10, mcp=10, rag=15, openai=10, claude=10, agent=10
- F15 | I work with Python, FastAPI, Flask, Django, WebSockets, REST APIs, ETL pipelines, Playwright, SeleniumBase, SQL, JavaScript, TypeScript and Node.js. | master.yaml:L87 (cv.sections.skills[2].details) | kw: python=10, fastapi=10, etl=15, playwright=10, pipeline=5
- F16 | I work with MongoDB, MySQL, Redis, FAISS, vector databases, Docker, AWS and GCP. | master.yaml:L89 (cv.sections.skills[3].details) | kw: mongodb=10
- F17 | I have 4 years of experience shipping agentic AI, LLM and data systems. | master.yaml:L24 (cv.sections.summary[0]) | kw: ai=5
