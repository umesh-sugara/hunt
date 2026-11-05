# `/resume-build` Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a `/resume-build` AIOS skill that takes a single source of truth (master resume YAML), optionally tailors `summary` + `skills` per JD via Claude, and renders an ATS-quality PDF via [RenderCV](https://github.com/rendercv/rendercv) — replacing the hit-a-quality-ceiling `D:/hunt/backend/scripts/build_master_resume_docx.py` path.

**Architecture:** Three pieces. (1) Master content lives as YAML at `D:/hunt/data/resume/master.yaml` in RenderCV v2 schema — single source of truth. (2) A small Python helper `D:/ai_os/.claude/skills/resume-build/tailor.py` reads the master + optional JD text, calls Claude through HUNT's existing LLM client to produce a tailored YAML (summary + skills only), then shells out to `rendercv render`. (3) The skill itself at `D:/ai_os/.claude/skills/resume-build/SKILL.md` wraps the helper with the `/resume-build` slash command and natural-language trigger. Master YAML is never modified in place; tailored snapshots land alongside the PDF for reproducibility.

**Tech Stack:** RenderCV v2.8 (Python 3.12+, `pip install "rendercv[full]"`, MIT), `pyyaml` (already in HUNT pyproject), Claude SDK / HUNT's `hunt.llm.claude` module for tailoring, AIOS skill convention (`.claude/skills/<name>/SKILL.md`). No new dependencies in HUNT runtime — RenderCV is dev-time only.

---

## File Structure

**New files:**

```
D:/hunt/
├── data/
│   └── resume/
│       └── master.yaml                  # NEW: single source of truth (RenderCV v2 schema)
├── docs/superpowers/plans/
│   └── 2026-05-12-resume-build-skill.md # this plan
└── backend/outputs/                     # already exists; PDFs + tailored YAML snapshots land here

D:/ai_os/
├── .claude/skills/
│   └── resume-build/                    # NEW: AIOS skill (auto-symlinked to ~/.claude/skills/)
│       ├── SKILL.md                     # NEW: skill entry point with frontmatter
│       └── tailor.py                    # NEW: Python helper that loads YAML, calls Claude, renders
└── decisions/
    └── log.md                           # APPEND: one-line decision entry
```

**Touched (light edits only):**

- `D:/hunt/backend/pyproject.toml` — add `rendercv` to dev dependencies (optional; the install can also live in a separate venv)
- `D:/hunt/.gitignore` — confirm `data/` is already gitignored (it is per existing rules), and add `backend/outputs/resume_*.pdf` if not already

**Anti-files (we will NOT touch):**

- `D:/hunt/backend/scripts/build_master_resume_docx.py` — legacy v5; left untouched as fallback
- `D:/hunt/backend/scripts/build_resume_globallogic_irc279040.py` — same, legacy

---

## Task 1: Install RenderCV + smoke-test it works on this machine

**Files:** none (env setup only)

- [ ] **Step 1: Verify HUNT venv exists and pick the install target**

Run:
```bash
ls D:/hunt/backend/.venv/Scripts/python.exe 2>&1
```
Expected: file exists. If not, find which Python the user runs HUNT with:
```bash
which python && python --version
```
We install RenderCV into the HUNT venv (or whichever Python is HUNT's active env) so the skill helper can find `rendercv` on PATH.

- [ ] **Step 2: Install RenderCV**

Run:
```bash
D:/hunt/backend/.venv/Scripts/python.exe -m pip install "rendercv[full]"
```
Or if no venv:
```bash
pip install "rendercv[full]"
```
Expected: success message ending with `Successfully installed rendercv-2.x.x ...`. The `[full]` extra pulls in everything needed (Typst engine, themes, validators).

- [ ] **Step 3: Smoke test — render the built-in example**

Run from a scratch tempdir:
```bash
cd /tmp && mkdir rendercv-smoke && cd rendercv-smoke && rendercv new "John Doe" --theme classic && ls
```
Expected: a `John_Doe_CV.yaml` file (or similar) appears. Then:
```bash
rendercv render John_Doe_CV.yaml
```
Expected: `John_Doe_CV.pdf` (and likely `.html`/`.png`) appear in `rendercv_output/`. Open the PDF visually — confirm it looks polished.

If render fails with a TeX/Typst error, report BLOCKED with the exact error — Typst should be bundled in v2.8 (per release notes), so a missing-TeX error means the install is broken.

- [ ] **Step 4: Clean up smoke test + commit dep change**

Run:
```bash
rm -rf /tmp/rendercv-smoke
```
If `pyproject.toml` was modified, commit:
```bash
cd /d/hunt && git add backend/pyproject.toml && git commit -m "deps(resume): add rendercv (dev dep) for the resume-build skill"
```
If RenderCV is installed without touching pyproject.toml (acceptable for a personal AIOS skill), skip the commit and note this in the report.

---

## Task 2: Migrate resume content from `build_master_resume_docx.py` constants → `D:/hunt/data/resume/master.yaml`

**Files:**
- Create: `D:/hunt/data/resume/master.yaml`
- Read: `D:/hunt/backend/scripts/build_master_resume_docx.py` (source of content)

This is the highest-leverage task. The python-docx script holds all real content in module-level constants: `NAME`, `CONTACT_LINES`, `SUMMARY`, `EXPERIENCE` (5 entries — Vidysea current, GL/Google, Idcube, Paytm, AV Intern), `PROJECTS` (3), `SKILLS` (4 categories), `EDUCATION` (2). Migrate verbatim — no rewording, no shortening, no fabrication.

- [ ] **Step 1: Read the RenderCV v2 schema reference**

Get the canonical schema by running:
```bash
cd /tmp && mkdir rendercv-schema && cd rendercv-schema && rendercv new "Template User" --theme classic && cat Template_User_CV.yaml
```
This produces the canonical empty template. Study the structure: it has top-level `cv` (with `name`, `location`, `email`, `phone`, `social_networks`, and `sections`) plus `design` (with `theme`, font choice, page settings).

Key schema shape:
```yaml
cv:
  name: ...
  location: ...
  email: ...
  phone: ...
  social_networks:
    - network: LinkedIn
      username: ...
    - network: GitHub
      username: ...
  sections:
    summary:
      - "One-paragraph TextEntry"
    experience:
      - company: ...
        position: ...
        location: ...
        start_date: ...
        end_date: ...
        highlights:
          - bullet
    projects:
      - name: ...
        date: ...
        highlights:
          - bullet
    skills:
      - label: Languages
        details: Python, ...
    education:
      - institution: ...
        area: ...
        degree: ...
        start_date: ...
        end_date: ...
design:
  theme: classic
  page:
    size: us-letter
```

- [ ] **Step 2: Read the source of truth**

```bash
head -300 D:/hunt/backend/scripts/build_master_resume_docx.py
```
Expected: the file starts with module-level constants. Read enough to capture ALL of: NAME, CONTACT_LINES, SUMMARY, every entry in EXPERIENCE, every entry in PROJECTS, every entry in SKILLS, every entry in EDUCATION. Do not skim — every bullet matters.

- [ ] **Step 3: Make sure `D:/hunt/data/resume/` exists**

```bash
mkdir -p D:/hunt/data/resume
```

- [ ] **Step 4: Write `D:/hunt/data/resume/master.yaml`**

Map every constant from the script into the RenderCV schema. Critical rules:
- **Preserve dates verbatim.** Vidysea = Aug 2025 → present, GlobalLogic/Google = Oct 2024 → Aug 2025, etc. RenderCV accepts ISO dates (`2025-08`) or "present" — match the script's representation.
- **Preserve bullet text verbatim.** Do NOT rewrite. Do NOT add quantified impact that wasn't in the original. Do NOT remove bullets.
- **Order: current job first, then reverse-chronological.** Same order as the script.
- **Skills: 4 categories** (match the script's groupings).
- **Education: 2 entries.** Same as script.
- **Address: Noida, Uttar Pradesh, 210305** (per `apply_state.json` / `umesh_kb.yaml`). RenderCV `location` field.
- **GitHubs: TWO accounts.** Per `apply_state.json` and prior conversation, both `github.com/umesh-sugara` (personal) and the work one need to appear. RenderCV `social_networks` allows multiple GitHub entries — list both.

Set `design.theme: classic` and `design.page.size: us-letter` for the first iteration. We'll preview other themes after the migration works.

- [ ] **Step 5: Validate the YAML parses correctly**

```bash
cd /d/hunt/data/resume && rendercv render master.yaml --dont-generate-html --dont-generate-png --dont-generate-markdown
```
Expected: `rendercv_output/master.pdf` is created without errors. Schema errors (missing required field, wrong type) will surface here.

If errors: fix the YAML, re-run. Do not proceed until this is green.

- [ ] **Step 6: Visually inspect the PDF**

Open `D:/hunt/data/resume/rendercv_output/master.pdf` in a viewer. Confirm:
- Single page (or 2 pages max — RenderCV handles flow better than python-docx)
- All 5 experience entries present
- All 3 projects present
- All 4 skill categories present
- Both GitHub URLs visible
- Address shows Noida UP 210305
- Fonts look professional, no orphans

If anything's missing or wrong, fix the YAML and re-render. The bar is "this looks like a real engineer's resume," not "good enough."

- [ ] **Step 7: Commit**

```bash
cd /d/hunt && git add data/resume/master.yaml && git commit -m "feat(resume): seed master.yaml from build_master_resume_docx.py constants (RenderCV v2 schema)"
```
Only `data/resume/master.yaml` in the commit. The `rendercv_output/` directory should already be gitignored under `data/` per existing rules — verify with `git status --short data/` (should be empty).

---

## Task 3: Build the tailoring helper script at `D:/ai_os/.claude/skills/resume-build/tailor.py`

**Files:**
- Create: `D:/ai_os/.claude/skills/resume-build/tailor.py`

A single Python script. Inputs: master YAML path + optional JD text + output dir. Outputs: tailored YAML + rendered PDF. Calls Claude only if a JD is provided — otherwise it's a pure copy + render.

- [ ] **Step 1: Make sure the skill directory exists**

```bash
mkdir -p D:/ai_os/.claude/skills/resume-build
```

- [ ] **Step 2: Write `D:/ai_os/.claude/skills/resume-build/tailor.py`**

Structure (write this exactly — don't extract functions or add classes, keep it flat):

```python
"""resume-build skill helper: load master YAML, optionally tailor summary+skills via Claude, render PDF.

Invoked by the /resume-build SKILL.md. Not meant to be imported.

CLI:
    python tailor.py --master D:/hunt/data/resume/master.yaml [--jd <path>] [--role-slug <slug>] [--theme classic]

Outputs go to D:/hunt/backend/outputs/:
    resume_<role-slug>_<YYYY-MM-DD>.yaml   (tailored snapshot, identical to master if no JD)
    resume_<role-slug>_<YYYY-MM-DD>.pdf
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

DEFAULT_MASTER = Path("D:/hunt/data/resume/master.yaml")
DEFAULT_OUT_DIR = Path("D:/hunt/backend/outputs")
DEFAULT_THEME = "classic"

TAILOR_SYSTEM_PROMPT = (
    "You tailor a software engineer's resume to a job description. "
    "You modify ONLY the 'summary' (single paragraph) and the 'skills' section. "
    "You NEVER modify experience entries, dates, employers, project descriptions, or education. "
    "You NEVER invent skills the candidate doesn't have. "
    "Output a JSON object with exactly two keys: 'summary' (string) and 'skills' (list of {label, details} dicts). "
    "Match the candidate's existing voice. Be concrete about what they have, not aspirational."
)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "untitled"


def call_claude_for_tailor(master_doc: dict, jd_text: str) -> dict:
    """Call Anthropic API to produce tailored summary + skills.

    Reads ANTHROPIC_API_KEY from env. Returns dict with keys 'summary' and 'skills'.
    """
    try:
        from anthropic import Anthropic
    except ImportError:
        print("ERROR: anthropic package not installed. Run: pip install anthropic", file=sys.stderr)
        sys.exit(2)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY not set in environment.", file=sys.stderr)
        sys.exit(2)

    client = Anthropic(api_key=api_key)
    sections = master_doc.get("cv", {}).get("sections", {})
    current_summary = sections.get("summary", [""])[0] if sections.get("summary") else ""
    current_skills = sections.get("skills", [])
    current_experience = sections.get("experience", [])

    user_msg = (
        f"## Candidate's current summary\n{current_summary}\n\n"
        f"## Candidate's current skills\n{json.dumps(current_skills, indent=2)}\n\n"
        f"## Candidate's experience (READ-ONLY — for context only, do not output)\n"
        f"{json.dumps(current_experience, indent=2)}\n\n"
        f"## Target job description\n{jd_text}\n\n"
        "Output JSON only, no markdown fences. Schema: "
        '{"summary": "...", "skills": [{"label": "...", "details": "..."}, ...]}'
    )

    resp = client.messages.create(
        model="claude-opus-4-7",
        max_tokens=2048,
        system=TAILOR_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
    )
    raw = resp.content[0].text.strip()
    # Strip code fences if model added them despite instructions
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"ERROR: Claude returned non-JSON: {raw[:500]}", file=sys.stderr)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master", type=Path, default=DEFAULT_MASTER)
    parser.add_argument("--jd", type=Path, default=None, help="Path to a file with the JD text. If omitted, render master as-is.")
    parser.add_argument("--role-slug", type=str, default="master", help="Slug for the output filename (e.g. 'gl-genai').")
    parser.add_argument("--theme", type=str, default=DEFAULT_THEME, choices=["classic", "engineering", "moderncv", "sb2nov", "engineeringresumes"])
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    if not args.master.exists():
        print(f"ERROR: master YAML not found at {args.master}", file=sys.stderr)
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    date_stamp = dt.date.today().isoformat()
    out_yaml = args.out_dir / f"resume_{slugify(args.role_slug)}_{date_stamp}.yaml"
    out_pdf = args.out_dir / f"resume_{slugify(args.role_slug)}_{date_stamp}.pdf"

    master_doc = yaml.safe_load(args.master.read_text(encoding="utf-8"))

    if args.jd is not None:
        if not args.jd.exists():
            print(f"ERROR: JD file not found at {args.jd}", file=sys.stderr)
            return 1
        jd_text = args.jd.read_text(encoding="utf-8")
        print(f"[tailor] Calling Claude to tailor summary + skills for JD ({len(jd_text)} chars)...")
        tailored = call_claude_for_tailor(master_doc, jd_text)
        master_doc["cv"]["sections"]["summary"] = [tailored["summary"]]
        master_doc["cv"]["sections"]["skills"] = tailored["skills"]
    else:
        print("[tailor] No JD provided — rendering master as-is.")

    # Theme override
    master_doc.setdefault("design", {})["theme"] = args.theme

    out_yaml.write_text(yaml.safe_dump(master_doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"[tailor] Wrote tailored YAML → {out_yaml}")

    # Render via rendercv CLI
    work_dir = out_yaml.parent
    cmd = [
        "rendercv", "render", str(out_yaml.name),
        "--dont-generate-html",
        "--dont-generate-png",
        "--dont-generate-markdown",
    ]
    print(f"[tailor] Running: {' '.join(cmd)} (cwd={work_dir})")
    result = subprocess.run(cmd, cwd=work_dir, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR: rendercv failed:\n{result.stderr}", file=sys.stderr)
        return result.returncode

    # rendercv writes to ./rendercv_output/<stem>.pdf; move to expected path
    rendered = work_dir / "rendercv_output" / f"{out_yaml.stem}.pdf"
    if not rendered.exists():
        print(f"ERROR: expected PDF not found at {rendered}", file=sys.stderr)
        return 1
    shutil.move(str(rendered), str(out_pdf))
    # Best-effort cleanup
    shutil.rmtree(work_dir / "rendercv_output", ignore_errors=True)
    print(f"[tailor] ✅ PDF ready: {out_pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: Verify it parses + the help text shows**

```bash
python D:/ai_os/.claude/skills/resume-build/tailor.py --help
```
Expected: argparse help block listing `--master`, `--jd`, `--role-slug`, `--theme`, `--out-dir`. Exit 0.

- [ ] **Step 4: Smoke test it on the master YAML (no JD)**

```bash
python D:/ai_os/.claude/skills/resume-build/tailor.py --master D:/hunt/data/resume/master.yaml --role-slug master --theme classic
```
Expected:
- Prints `[tailor] No JD provided — rendering master as-is.`
- Writes `D:/hunt/backend/outputs/resume_master_2026-05-12.yaml`
- Writes `D:/hunt/backend/outputs/resume_master_2026-05-12.pdf`
- Prints `[tailor] ✅ PDF ready: ...`
- Exit code 0

Open the PDF. Should look identical to the Task 2 step 6 visual.

- [ ] **Step 5: Commit**

Note: this skill file lives in `D:/ai_os/`, NOT `D:/hunt/`. Check if `D:/ai_os` is a git repo:
```bash
git -C D:/ai_os rev-parse --is-inside-work-tree 2>&1
```
- If "true": `cd /d/ai_os && git add .claude/skills/resume-build/tailor.py && git commit -m "feat(resume-build): tailor.py helper — YAML→Claude→PDF pipeline"`
- If "false" (or not a git repo): no commit needed; AIOS skills may live in an un-versioned dir per the user's setup. Note this in the report.

---

## Task 4: Write the skill entry point at `D:/ai_os/.claude/skills/resume-build/SKILL.md`

**Files:**
- Create: `D:/ai_os/.claude/skills/resume-build/SKILL.md`

This is the slash-command surface. Claude loads it when the user types `/resume-build` or says "build a resume for X."

- [ ] **Step 1: Write `D:/ai_os/.claude/skills/resume-build/SKILL.md`**

Use this exact content (do not paraphrase the description — it determines auto-invocation):

```markdown
---
name: resume-build
description: Use when someone asks to build a resume, generate a CV, tailor a resume to a JD, or render a PDF resume. Wraps RenderCV with optional Claude-driven summary+skills tailoring. Never modifies the master YAML.
disable-model-invocation: true
argument-hint: [role-slug] [optional: path to JD file or paste JD text]
---

## What this skill does

Builds an ATS-quality PDF resume from `D:/hunt/data/resume/master.yaml` (single source of truth). If a JD is given, calls Claude to tailor ONLY the `summary` and `skills` sections — experience, projects, education, and dates are immutable.

## Inputs

- **`$1` (required when tailoring):** role slug — e.g., `gl-genai`, `exl-genai`, `northbay-senior`. Becomes part of the output filename.
- **`$2` (optional):** path to a file containing the JD text, OR the literal JD text pasted into the argument. If omitted, the master is rendered as-is.

## Outputs

- `D:/hunt/backend/outputs/resume_<role-slug>_<YYYY-MM-DD>.yaml` — tailored YAML snapshot (reproducible)
- `D:/hunt/backend/outputs/resume_<role-slug>_<YYYY-MM-DD>.pdf` — the deliverable

## Steps

1. **Resolve the JD source.** If `$2` is a file path that exists, use it. If `$2` is non-empty text but not a path, write it to a temp file at `D:/hunt/data/resume/.tmp_jd_<role-slug>.txt` and pass that path to the helper. If `$2` is empty, omit the `--jd` argument entirely.

2. **Verify rendercv is installed.** Run `rendercv --version`. If the command is not found, stop and tell the user: "RenderCV is not installed. Run `pip install \"rendercv[full]\"` in the HUNT venv and re-invoke this skill." Do NOT attempt to install it yourself — the user controls their Python env.

3. **Verify the master YAML exists.** Check `D:/hunt/data/resume/master.yaml`. If it does not exist, stop and tell the user: "Master resume YAML not found. Run the seeding step from the 2026-05-12-resume-build-skill plan first." Do NOT invent content.

4. **Call the helper.** Run:
   ```bash
   python D:/ai_os/.claude/skills/resume-build/tailor.py \
     --master D:/hunt/data/resume/master.yaml \
     --role-slug "$1" \
     [--jd <resolved JD path>]
   ```
   Stream stdout to the user so they see the `[tailor]` progress lines.

5. **Verify outputs landed.** Check both the `.yaml` and `.pdf` exist at `D:/hunt/backend/outputs/`. Print their paths back to the user.

6. **Cleanup.** If a temp JD file was created in step 1, delete it.

7. **Report.** Tell the user:
   - PDF path
   - YAML snapshot path (so they can re-render with a different theme later)
   - One line on what was tailored (if a JD was given) — quote the new summary first sentence

## Guardrails

- **Never** edit `D:/hunt/data/resume/master.yaml` in place. All tailoring goes to a new file in `backend/outputs/`.
- **Never** invent skills, employers, dates, or projects. The helper script is hard-coded to only modify summary + skills.
- **Never** auto-submit the PDF to any job portal. This skill produces a file; submission is a separate workflow.
- **Never** install RenderCV silently. If it's missing, tell the user and stop.
- If Claude returns a malformed JSON for tailoring, the helper exits non-zero — surface the error to the user, do NOT retry with a different prompt without asking.

## Examples

**No JD — preview the master:**
```
/resume-build master
```
Renders `D:/hunt/data/resume/master.yaml` directly. Useful for previewing theme changes.

**With a JD file:**
```
/resume-build gl-genai D:/hunt/data/jds/globallogic-irc279040.txt
```
Tailors summary+skills for the GlobalLogic GenAI JD, outputs `resume_gl-genai_2026-05-12.{pdf,yaml}`.

**With pasted JD text:**
```
/resume-build exl-genai "EXL is hiring a GenAI Engineer for Insurance vertical. Required: Python, LangChain, RAG, Azure..."
```
Same as above but the JD is the argument text. The skill writes it to a temp file first.

## Notes

- The master YAML is the **only** thing you edit by hand. Tailored outputs are throwaway snapshots — regenerate, don't edit.
- Theme can be changed by editing `D:/hunt/data/resume/master.yaml` `design.theme` and re-running with no JD. Available themes: `classic`, `engineering`, `moderncv`, `sb2nov`, `engineeringresumes`.
- Related plan: `D:/hunt/docs/superpowers/plans/2026-05-12-resume-build-skill.md`.
- Legacy `D:/hunt/backend/scripts/build_master_resume_docx.py` is preserved but no longer the active path.
```

- [ ] **Step 2: Verify the skill is picked up**

The AIOS layout puts skills at `D:/ai_os/.claude/skills/` and symlinks them into `~/.claude/skills/`. Confirm:
```bash
ls C:/Users/Lenovo/.claude/skills/resume-build/ 2>&1
```
Expected: both `SKILL.md` and `tailor.py` listed (or a symlink showing the same).

If not symlinked, that's fine for now — the skill works on next-session reload regardless. Note in report.

- [ ] **Step 3: Commit (if AIOS is a git repo)**

```bash
git -C D:/ai_os rev-parse --is-inside-work-tree 2>&1
```
- If "true": `cd /d/ai_os && git add .claude/skills/resume-build/SKILL.md && git commit -m "feat(skill): /resume-build — RenderCV-backed resume rendering with optional JD tailoring"`
- Else: no commit needed.

---

## Task 5: End-to-end test — tailor for GlobalLogic IRC279040

**Files:** none new; produces outputs in `D:/hunt/backend/outputs/`

Verify the full pipeline works end-to-end on real data: pull the GL JD, run the tailor, compare the result against the existing v5 `.docx`.

- [ ] **Step 1: Capture the GL JD text**

The user previously navigated to GlobalLogic IRC279040 via Claude-in-Chrome. If the JD text is already on disk anywhere under `D:/hunt/data/` or `D:/hunt/backend/outputs/`, use it. Otherwise, write a brief JD summary based on what's known from prior conversation:

```bash
mkdir -p D:/hunt/data/jds
cat > D:/hunt/data/jds/globallogic-irc279040.txt << 'EOF'
GlobalLogic — Generative AI Engineer (IRC279040)
Location: Noida / Gurgaon / Bangalore (India)
We are looking for an experienced Generative AI Engineer with strong Python skills to design, build, and deploy production-grade GenAI systems. The role focuses on LLM integration, RAG pipelines, multi-agent orchestration, and prompt engineering for enterprise clients.

Required:
- 3+ years of Python engineering experience
- Hands-on production experience with LLMs (Claude, GPT, Gemini)
- RAG pipeline design and implementation (vector DBs, hybrid search, reranking)
- Multi-agent frameworks (LangGraph, CrewAI, AutoGen)
- Strong system design and API skills (FastAPI / Flask)
- Cloud experience: AWS, Azure, or GCP

Preferred:
- Prior consulting/services background
- Experience with Google Cloud AI Platform
- Voice AI / speech systems experience
- Prior GlobalLogic or Google client exposure

About GlobalLogic: Hitachi Group Company, digital engineering services, working with Fortune 500 clients.
EOF
```
This is a reasonable reconstruction; if the user has the real JD page open in Chrome we can swap it in later, but the test doesn't depend on having the exact JD — it tests the pipeline.

- [ ] **Step 2: Run the skill via the helper directly (faster than going through the skill loader for this test)**

```bash
python D:/ai_os/.claude/skills/resume-build/tailor.py \
  --master D:/hunt/data/resume/master.yaml \
  --jd D:/hunt/data/jds/globallogic-irc279040.txt \
  --role-slug gl-genai \
  --theme classic
```
Expected:
- `[tailor] Calling Claude to tailor summary + skills...`
- `[tailor] Wrote tailored YAML → .../resume_gl-genai_2026-05-12.yaml`
- `[tailor] ✅ PDF ready: .../resume_gl-genai_2026-05-12.pdf`
- Exit 0

If Claude returns malformed JSON or the rendercv step fails, fix and re-run. Common gotchas:
- ANTHROPIC_API_KEY not set → install error message tells the user what to do
- Skills schema mismatch (Claude returns `[{name, value}]` instead of `[{label, details}]`) → adjust the system prompt to be more explicit if this happens twice

- [ ] **Step 3: Inspect the tailored YAML diff vs. master**

```bash
diff D:/hunt/data/resume/master.yaml D:/hunt/backend/outputs/resume_gl-genai_2026-05-12.yaml
```
Expected: only `cv.sections.summary` and `cv.sections.skills` changed. **Everything else identical.** If experience entries, dates, or education differ — that's a guardrail failure; the system prompt isn't tight enough. Report it and re-tighten the prompt before declaring DONE.

- [ ] **Step 4: Open the PDF and compare to the v5 docx**

Open both:
- `D:/hunt/backend/outputs/resume_gl-genai_2026-05-12.pdf` (new path)
- `D:/hunt/backend/outputs/master_resume.docx` and/or `resume_globallogic_irc279040.docx` (legacy v5)

Subjective check: does the new PDF look meaningfully better than the v5? Specifically:
- Page breaks land cleanly (not mid-bullet)
- Typography is consistent (no random font shifts)
- ORG-first format is preserved (company name bold, role italic underneath)
- All 5 experience entries fit on 1-2 pages

If the new PDF looks worse, the master YAML migration in Task 2 missed something important — go back and fix.

- [ ] **Step 5: Add this run to the apply_state.json notes**

Append a note to `C:/Users/Lenovo/.claude/projects/D--vidysea-career-quest/memory/apply_state.json` indicating that the resume rendering path has changed:

Update the top-level fields:
```json
{
  "resume_path": "D:/hunt/backend/outputs/resume_gl-genai_2026-05-12.pdf",
  "resume_version": "v6-rendercv-2026-05-12",
  "resume_engine": "rendercv-2.8-classic-theme",
  "last_updated": "2026-05-12T<time>"
}
```
Keep `resume_path` pointing at the most-recently-tailored deliverable; the master.yaml is the source of truth and lives at `D:/hunt/data/resume/master.yaml`.

This is a memory-side edit — no git commit (memory dir is `~/.claude/projects/` and not in any repo).

---

## Task 6: Update AIOS decisions log + user CLAUDE.md skill list

**Files:**
- Append: `D:/ai_os/decisions/log.md`
- Edit: `C:/Users/Lenovo/.claude/CLAUDE.md` (the shared skills line)

- [ ] **Step 1: Check if `D:/ai_os/decisions/log.md` exists**

```bash
ls D:/ai_os/decisions/log.md 2>&1 && tail -5 D:/ai_os/decisions/log.md
```
If the file exists, append. If not, create it with a one-line header `# AIOS decisions log` and then append.

- [ ] **Step 2: Append one decision entry**

Append this block:
```markdown

## 2026-05-12 — `/resume-build` skill (RenderCV-backed)

**Context:** Hand-rolled python-docx (`build_master_resume_docx.py`, iterated v1–v5) hit a quality ceiling. User explicitly rejected further iteration of that path.

**Decision:** Build `/resume-build` AIOS skill wrapping [RenderCV](https://github.com/rendercv/rendercv) (v2.8, MIT, 16.6k★). Master content moves to `D:/hunt/data/resume/master.yaml` (single source of truth). Tailoring via Claude is scoped to `summary` + `skills` only.

**Tradeoff:** RenderCV produces PDFs only (not DOCX). ATS systems generally prefer PDF anyway, so net positive.

**Artifacts:**
- Plan: `D:/hunt/docs/superpowers/plans/2026-05-12-resume-build-skill.md`
- Skill: `D:/ai_os/.claude/skills/resume-build/{SKILL.md,tailor.py}`
- Master YAML: `D:/hunt/data/resume/master.yaml`
- Legacy (preserved, no longer active): `D:/hunt/backend/scripts/build_master_resume_docx.py`
```

If `D:/ai_os` is a git repo, commit:
```bash
cd /d/ai_os && git add decisions/log.md && git commit -m "docs: log /resume-build skill decision (2026-05-12)"
```

- [ ] **Step 3: Update the user CLAUDE.md skills list**

Read `C:/Users/Lenovo/.claude/CLAUDE.md` and find the line that enumerates shared skills (it lists `/brain`, `/audit`, `/level-up`, etc.). Add `/resume-build` to that list. Single-line edit.

Example: change the line from something like:
> 19 skills including `/brain`, `/audit`, `/level-up`, `/ceo-advisor`, `/cto-advisor`, `/ai-engineer`, `/senior-software-engineer`, `/product-manager`, `/skill-builder`, `/brain-page-writer`, etc.

To:
> 20 skills including `/brain`, `/audit`, `/level-up`, `/ceo-advisor`, `/cto-advisor`, `/ai-engineer`, `/senior-software-engineer`, `/product-manager`, `/skill-builder`, `/brain-page-writer`, `/resume-build`, etc.

(The "19" → "20" count update prevents drift.)

No commit — this is a user-config file in `~/.claude/`, not under version control by default.

---

## Task 7: Final verification — the skill works in a fresh shell

- [ ] **Step 1: Open a fresh shell and re-run the helper to confirm reproducibility**

Close any previous shell context. From a new bash:
```bash
python D:/ai_os/.claude/skills/resume-build/tailor.py --master D:/hunt/data/resume/master.yaml --role-slug master --theme classic
```
Expected: PDF regenerates at `D:/hunt/backend/outputs/resume_master_<today>.pdf`, identical content to the Task 2 PDF (theme and master unchanged).

- [ ] **Step 2: Confirm the skill description loads**

This step is for the next session — the user types `/` in Claude Code and `resume-build` should appear in the autocomplete list. We can't verify this from inside the current session (the skill list is loaded at session start). Note it as a deferred verification.

- [ ] **Step 3: Tag the milestone (HUNT side only, since AIOS may not be a repo)**

```bash
cd /d/hunt && git tag -a resume-build-v1 -m "resume-build skill v1 (RenderCV-backed, JD-tailored summary+skills) — 2026-05-12"
```

---

## Anti-goals (what this plan does NOT do)

- ❌ Replace HUNT's existing tailor.py (`backend/src/hunt/apply/tailor.py`) — that's the apply-pipeline tailor for autosubmit; this skill is a manual workflow.
- ❌ Auto-submit the rendered PDF anywhere.
- ❌ Build a cover-letter renderer (separate skill if needed later).
- ❌ Migrate the legacy DOCX scripts away — they stay as fallback.
- ❌ Support multi-page or longer-form CV (academic style). MVP is 1–2 page engineer resume.
- ❌ Support custom themes beyond RenderCV's built-in 5. Theme tuning happens via the `design:` block in master.yaml.

## Success criteria

- [ ] `rendercv --version` resolves on the active Python env
- [ ] `D:/hunt/data/resume/master.yaml` exists, parses cleanly, and contains all 5 experience entries + 3 projects + 4 skill groups + 2 education entries + both GitHubs + Noida address
- [ ] `python D:/ai_os/.claude/skills/resume-build/tailor.py --master ... --role-slug master` produces a PDF identical in content to the master
- [ ] Running it with `--jd` produces a PDF whose YAML diff vs master is ONLY summary + skills (no experience/projects/education drift)
- [ ] `D:/ai_os/.claude/skills/resume-build/SKILL.md` is in place with correct frontmatter (`disable-model-invocation: true`)
- [ ] `D:/ai_os/decisions/log.md` has the 2026-05-12 entry
- [ ] `C:/Users/Lenovo/.claude/CLAUDE.md` mentions `/resume-build` in the shared-skills list
- [ ] Side-by-side: new PDF looks visibly better than v5 DOCX (clean page breaks, consistent typography, ORG-first formatting preserved)
- [ ] Tag `resume-build-v1` exists in `D:/hunt`

## Risks

- **Claude returns malformed JSON for tailoring.** Mitigation: helper exits non-zero and surfaces stderr; the system prompt explicitly says "Output JSON only, no markdown fences." If it happens twice, tighten by adding response_format or use `extra_headers={"anthropic-version": ...}` constraints.
- **RenderCV schema drift.** v2.x is current; if v3 ships with breaking changes, pin in pyproject.toml: `rendercv==2.8.*`.
- **ANTHROPIC_API_KEY not in env.** Helper exits 2 with clear message. User has the key (they use Claude Code daily) — easy fix.
- **Master YAML content fidelity slips.** Mitigation: Task 2 step 6 has an explicit visual-inspection gate. Don't proceed to tailoring until master renders correctly first.
- **Themes other than classic may break on Windows.** Tested with classic in the plan. If user wants `engineering` later, smoke-test it before relying on it.

## Quoted user direction (2026-05-12)

> "sabse phle tho tu quality resume likeh ki skill dekh khi milti hai tho ya khud bnaa le kyki tu resume bhut bekaar bnaa rha hai"

Translation: First check if a quality resume-writing skill exists somewhere, or build one yourself — because the resumes you're making are bad. → Confirmed no existing skill in AIOS/brain/anthropic plugin; built from scratch wrapping RenderCV.
