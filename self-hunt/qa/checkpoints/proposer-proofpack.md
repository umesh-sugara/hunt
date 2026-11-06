# Checkpoint — proposer-proofpack (cycle 0, checker, 2026-11-06)
Policy: proportional-verification/2026-10-19.17 · result: PASS · code state 19f3c39 (HEAD 27a2c81 adds only the manifest)
- `python -m pytest -q tests` -> 71 passed; scope: whole tests dir (71 collected); code blobs: selfhunt/*.py, skills/proof-pack/SKILL.md, tests/test_proposer.py at 19f3c39; no config, conftest or dependency lock; Python 3.11 win32; resume file D:/hunt/data/resume/master.yaml read-only
- `python -m selfhunt mark 000000000000 sent` -> exit 1, "never recorded as a lead"
- falsification C1-C6 in scratch copies (selfhunt-chk/row-C*): green/red/green each, rows as in the manifest table
- own probes: guard on 9 fabricated drafts, 26-lead max-words probe (115 words max, all guard-clean)
- checker: claude-sonnet-5-5 subagent; verdict qa/verdicts/proposer-proofpack.md
