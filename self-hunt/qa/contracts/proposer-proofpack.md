# Contract — proposer-proofpack (unit 2)

Source: docs/spec.md R7, R8 (approved 2026-11-06); docs/plan.md unit 2. Criticality: high (reputation).

- [C1] (serves: intent#O2) `skills/proof-pack/SKILL.md` holds the proof pack as numbered fact lines, each true and traceable to a cited line of Umesh's own resume source (`D:/hunt` master resume YAML). `selfhunt/proofpack.py` loads it into typed facts; `rank.py` reads its keywords from the loaded pack instead of a hard-coded dict, with every unit-1 rank test still green.
- [C2] (serves: intent#O2) `proposer` drafts at most 150 words for each top lead, deterministically (no LLM, no network), from the lead's title/company and the proof-pack facts that match it. Each draft lists the fact ids it used.
- [C3] (serves: intent#O2) A guard rejects any draft containing a claim not in the proof pack: every number, percentage and capitalised term in a draft appears in a used fact, the lead text or the fixed template. A test with a fabricated-claim draft shows the guard failing it.
- [C4] (serves: intent#O1, intent#O2) The daily digest shows each top lead's draft (neutralised like other feed text); a draft that fails the guard is withheld with the reason, never shown.
- [C5] (serves: intent#O3) `python -m selfhunt mark <lead-id> sent|won|lost|dead [--amount-inr N]` appends one ledger event; an id never recorded as a lead is refused; `won` with an amount also records revenue so `summary` reflects it. The ledger stays append-only.
- [C6] (serves: all) Unit 1's C7 still holds: no new network code, no POST, no send, login or submit path; nothing outside net.py names a network library.
