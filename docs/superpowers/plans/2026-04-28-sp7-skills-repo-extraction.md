# SP-7 — Skills Repo Extraction Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Extract every LLM system prompt + agent config from `hunt/` into a standalone, versioned, project-agnostic Python package `skills/` (separate repo). After this sub-project, HUNT depends on `skills>=1.0.0` for all prompts; future projects install the same package.

**Architecture:** A new sibling repo `skills/` at `D:\skills` (or wherever the user places it) with:
- `prompts/*.md` — every system prompt as a markdown file
- `skills/__init__.py` — `load_prompt(name) -> str` API
- `pyproject.toml` — installable as `pip install -e ../skills` for local dev
- `VERSION` semver file
- Optional Claude Code plugin manifest for use in other projects

HUNT replaces inline prompt strings with `from skills import load_prompt` calls. Tests still pass because prompts are unchanged.

**This sub-project is a refactor, not a feature.** No new tests; existing tests continue to pass against unchanged behavior.

---

## File Structure

**New repo at `D:\skills`:**
- `pyproject.toml`
- `VERSION` (`1.0.0`)
- `README.md`
- `skills/__init__.py` — public API `load_prompt`
- `skills/_loader.py` — internal helper
- `skills/prompts/resume_extract.md`
- `skills/prompts/jd_extract.md`
- `skills/prompts/legitimacy_score.md`
- `skills/prompts/resume_tailor.md`
- `skills/prompts/critic_review.md`
- `skills/prompts/email_classify.md`
- `skills/prompts/question_bank.md`
- `skills/prompts/answer_score.md`
- `skills/prompts/reflection_digest.md`

**HUNT modified files (replace inline `_SYSTEM = """..."""` with `_SYSTEM = load_prompt("...")`):**
- `backend/src/hunt/ingest/resume.py`
- `backend/src/hunt/jobs/sources/url_paste.py`
- `backend/src/hunt/jobs/legitimacy.py`
- `backend/src/hunt/apply/tailor.py`
- `backend/src/hunt/apply/critic.py`
- `backend/src/hunt/email/classifier.py`
- `backend/src/hunt/coach/question_bank.py`
- `backend/src/hunt/coach/scorer.py`
- `backend/src/hunt/reflect/digest.py`
- `backend/pyproject.toml` — add `skills>=1.0.0` dep (local install: `pip install -e ../../skills` from inside the backend container)
- `backend/Dockerfile` — copy `../../skills` into the image and install it

---

## Phase A — Create the skills repo

### Task A1: Initialize `skills/` repo

Choose location: `D:\skills` (sibling of `D:\hunt`).

- [ ] Create directory + git init:
```bash
cd D:/
mkdir skills
cd skills
git init
```

- [ ] Create `pyproject.toml`:
```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "skills"
version = "1.0.0"
description = "Reusable prompts + agent configs for LangGraph-style autonomous projects"
requires-python = ">=3.11"
dependencies = []

[tool.hatch.build.targets.wheel]
packages = ["skills"]
include = ["skills/prompts/*.md"]

[tool.hatch.build.targets.wheel.force-include]
"skills/prompts" = "skills/prompts"
```

- [ ] Create `VERSION`:
```
1.0.0
```

- [ ] Create `README.md`:
```markdown
# skills

Reusable prompts + agent configs for autonomous-agent projects (HUNT and successors).

## Install

Local development:
```bash
pip install -e /path/to/skills
```

## Usage

```python
from skills import load_prompt

system = load_prompt("resume_tailor")
```

## Versioning

Semver. Major bump for breaking prompt changes; minor for new prompts; patch for wording tweaks.
```

- [ ] Create `skills/__init__.py`:
```python
"""Reusable prompts + agent configs."""

from skills._loader import load_prompt

__all__ = ["load_prompt"]
__version__ = "1.0.0"
```

- [ ] Create `skills/_loader.py`:
```python
from functools import lru_cache
from pathlib import Path


_PROMPTS_DIR = Path(__file__).parent / "prompts"


@lru_cache(maxsize=64)
def load_prompt(name: str) -> str:
    """Load a prompt by name (without extension) from skills/prompts/."""
    path = _PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {name} (looked at {path})")
    return path.read_text(encoding="utf-8").strip()
```

- [ ] Initial commit:
```bash
cd D:/skills
git add pyproject.toml VERSION README.md skills/
git commit -m "feat: initial skills package skeleton"
```

---

### Task A2: Extract all 9 prompts to markdown files

For each source file in HUNT, copy the `_SYSTEM = """..."""` content into a markdown file under `skills/prompts/`. The markdown files are plain text — no code fences needed.

- [ ] **`skills/prompts/resume_extract.md`**: copy from `D:/hunt/backend/src/hunt/ingest/resume.py`'s `_SYSTEM` constant
- [ ] **`skills/prompts/jd_extract.md`**: from `D:/hunt/backend/src/hunt/jobs/sources/url_paste.py`'s `_SYSTEM`
- [ ] **`skills/prompts/legitimacy_score.md`**: from `D:/hunt/backend/src/hunt/jobs/legitimacy.py`'s `_PROMPT`
- [ ] **`skills/prompts/resume_tailor.md`**: from `D:/hunt/backend/src/hunt/apply/tailor.py`'s `_SYSTEM`
- [ ] **`skills/prompts/critic_review.md`**: from `D:/hunt/backend/src/hunt/apply/critic.py`'s `_SYSTEM`
- [ ] **`skills/prompts/email_classify.md`**: from `D:/hunt/backend/src/hunt/email/classifier.py`'s `_PROMPT` (note: keep `{subject}`/`{from_addr}`/`{body}` placeholders intact — they are `.format()`-substituted at call time)
- [ ] **`skills/prompts/question_bank.md`**: from `D:/hunt/backend/src/hunt/coach/question_bank.py`'s `_SYSTEM`
- [ ] **`skills/prompts/answer_score.md`**: from `D:/hunt/backend/src/hunt/coach/scorer.py`'s `_SYSTEM`
- [ ] **`skills/prompts/reflection_digest.md`**: from `D:/hunt/backend/src/hunt/reflect/digest.py`'s `_SYSTEM`

For prompts that contain `{` literal braces in JSON schemas (legitimacy_score, email_classify), the markdown file should keep them as `{` (single brace). The HUNT call site uses `.format(**kwargs)` so any genuine `{var}` placeholders need to remain. Be careful to escape JSON example braces as `{{` / `}}` ONLY if the call site `.format()`s the prompt; otherwise leave them as `{`.

- [ ] Commit:
```bash
cd D:/skills
git add skills/prompts/
git commit -m "feat: extract all 9 HUNT prompts into skills/prompts/"
```

---

## Phase B — Wire HUNT to use `skills`

### Task B1: Add skills dependency in HUNT

- [ ] In `D:/hunt/backend/pyproject.toml`, add to `dependencies`:
```
"skills>=1.0,<2.0",
```

- [ ] Modify `D:/hunt/backend/Dockerfile` to copy + install the skills repo from outside the build context. The simplest approach: add a build arg or use docker-compose's build context to include `D:/skills`.

  Update `D:/hunt/docker-compose.yml` backend service:
  ```yaml
    backend:
      build:
        context: ..             # parent dir contains both hunt/ and skills/
        dockerfile: hunt/backend/Dockerfile
      ...
  ```

  Update `D:/hunt/backend/Dockerfile` to install the local `skills` package:
  ```dockerfile
  COPY skills /skills
  RUN pip install -e /skills
  COPY hunt/backend/pyproject.toml ./
  RUN pip install -e ".[dev]"
  COPY hunt/backend/src ./src
  COPY hunt/backend/tests ./tests
  ```

  This is invasive — it changes the build context. **Alternative:** vendor `skills` into the image via a git checkout step:
  ```dockerfile
  ARG SKILLS_GIT_URL
  RUN if [ -n "$SKILLS_GIT_URL" ]; then \
        git clone --depth 1 "$SKILLS_GIT_URL" /skills && pip install -e /skills; \
      fi
  ```

  Pick whichever fits your deployment. Document the choice in README.

- [ ] Commit:
```bash
cd D:/hunt
git add backend/pyproject.toml backend/Dockerfile docker-compose.yml
git commit -m "chore(deps): add skills package + wire into Docker build"
```

---

### Task B2: Replace inline prompts with `load_prompt(...)`

For each of the 9 source files, replace the `_SYSTEM = """..."""` constant with:

```python
from skills import load_prompt

_SYSTEM = load_prompt("resume_tailor")  # or whatever the prompt name is
```

For `legitimacy.py` and `classifier.py` which use `_PROMPT` with `.format()` placeholders, keep the `.format()` call:

```python
_PROMPT = load_prompt("legitimacy_score")  # template string with {placeholders}
# ... later:
prompt = _PROMPT.format(title=..., company=..., url=..., description=...)
```

- [ ] Update each of the 9 files. Keep call signatures unchanged.
- [ ] Run full backend suite — should still pass:
```bash
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```
Expect: same passing count as before SP-7 (no behavior change).
- [ ] Commit each file as its own commit OR one combined commit:
```bash
cd D:/hunt
git add backend/src/hunt/ingest/resume.py backend/src/hunt/jobs/sources/url_paste.py \
        backend/src/hunt/jobs/legitimacy.py backend/src/hunt/apply/tailor.py \
        backend/src/hunt/apply/critic.py backend/src/hunt/email/classifier.py \
        backend/src/hunt/coach/question_bank.py backend/src/hunt/coach/scorer.py \
        backend/src/hunt/reflect/digest.py
git commit -m "refactor: load all LLM prompts from skills package"
```

---

### Task B3: Tag both repos

- [ ] In `skills/`:
```bash
cd D:/skills
git tag -a v1.0.0 -m "Initial release: 9 prompts extracted from HUNT"
```

- [ ] In `hunt/`:
```bash
cd D:/hunt
git tag -a sp7-skills-extracted -m "SP-7 complete: prompts moved to skills package"
```

- [ ] Update HUNT README — SP-7 ✅, only SP-8 deferred. Commit.

---

## Acceptance Criteria

- [ ] `D:/skills` exists with 9 prompt files + working `load_prompt` API
- [ ] `D:/hunt/backend/src/hunt/**` no longer contains any `_SYSTEM = """..."""` blocks of significant length (just the `load_prompt(...)` call)
- [ ] HUNT backend tests pass unchanged (≥ existing count)
- [ ] `pip install -e D:/skills` works in a fresh venv
- [ ] `from skills import load_prompt; load_prompt("resume_tailor")` returns the prompt text
- [ ] Both repos tagged

## Out of Scope

- Publishing `skills` to PyPI (do when first second-project consumer exists)
- Claude Code plugin manifest for `skills` (add when CC plugin needs it)
- Templating engine integration (Jinja2 — defer; current `.format()` works)
- Versioning per-prompt (single repo version covers all for v1)

## When to actually execute SP-7

This refactor is a **maintainability-only** change. Defer it until either:
1. A second project starts and wants to share prompts, OR
2. The prompts grow large enough that inline strings hurt readability, OR
3. The user explicitly asks for it.

Until then, keeping prompts inline is fine. The plan documents *how* to extract when needed.
