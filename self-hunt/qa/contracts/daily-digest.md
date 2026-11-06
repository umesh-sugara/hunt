# Contract — daily-digest (unit ledger-scout-digest)

Source: docs/spec.md R1–R6, R11 (approved 2026-11-06). Criticality: medium.

- [C1] (serves: intent#O1) Each source (HN Seeking-freelancer thread, RemoteOK, We Work Remotely, HUNT ATS boards) parses its recorded payload into typed `Lead`s with a stable id; a lead already in the ledger is not reported again.
- [C2] (serves: intent#O1) Deterministic filters run before ranking and drop: edtech/education/blocked terms, a parsed budget below $100 fixed or $25/h, board/ATS jobs with no contract/freelance/part-time signal, and already-seen ids.
- [C3] (serves: intent#O1) Ranking gives every lead a 0–100 fit score from proof-pack keywords, with `why` (matched terms) and `red_flags`, and keeps the top N (default 10), highest first.
- [C4] (serves: intent#O1) A run writes `digests/<date>.md`; the same markdown is the GitHub issue body. Zero leads and failed sources are stated in the digest. Issue creation targets only `umesh-sugara/hunt` and refuses any other repo.
- [C5] (serves: intent#O3, intent#O6) The ledger is append-only JSONL; `summary` reports leads, spend (INR), revenue (INR), the current milestone and the kill-switch state (spend ≥ ₹1,000 with ₹0 revenue, or ≥ 60 days with ₹0 revenue).
- [C6] (serves: intent#O3) Every run appends one trace line (sources with counts or errors, lead counts, tokens, cost, partial flag). Exceeding the daily token cap stops ranking and marks the run partial.
- [C7] (serves: all) No code path performs anything but HTTP GET to allowlisted hosts (the four sources + GitHub); a request to any other host or with any other method is refused. No send/login/submit code exists.
