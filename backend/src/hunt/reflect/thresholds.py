from __future__ import annotations

from pydantic import BaseModel, Field


DEFAULT_MATCH_THRESHOLD = 0.70
DEFAULT_LEGITIMACY_THRESHOLD = 0.85
MIN_SAMPLES = 10


class ThresholdSuggestion(BaseModel):
    match_threshold: float
    legitimacy_threshold: float
    notes: list[str] = Field(default_factory=list)


def _conversion_above(jobs: list[dict], field: str, threshold: float) -> tuple[int, int]:
    """Return (above_threshold_converted, above_threshold_total) for jobs with terminal status."""
    above = [j for j in jobs if j.get(field, 0.0) >= threshold and j.get("status") in {"interview", "offer", "rejected"}]
    converted = sum(1 for j in above if j.get("status") in {"interview", "offer"})
    return converted, len(above)


def _conversion_below(jobs: list[dict], field: str, threshold: float) -> tuple[int, int]:
    below = [j for j in jobs if j.get(field, 0.0) < threshold and j.get("status") in {"interview", "offer", "rejected"}]
    converted = sum(1 for j in below if j.get("status") in {"interview", "offer"})
    return converted, len(below)


def suggest_thresholds(*, jobs: list[dict]) -> ThresholdSuggestion:
    """Deterministic threshold suggester based on conversion rate by score bucket.

    Heuristics:
    - If jobs below match_threshold convert significantly less than above → keep or raise.
    - If jobs above and below convert similarly → safe to lower (cast a wider net).
    - Same logic for legitimacy.
    - Always return MIN/MAX-bounded values.
    """
    notes: list[str] = []
    match_t = DEFAULT_MATCH_THRESHOLD
    legit_t = DEFAULT_LEGITIMACY_THRESHOLD

    if len(jobs) < MIN_SAMPLES:
        notes.append(f"only {len(jobs)} samples; thresholds remain at defaults until {MIN_SAMPLES}+ outcomes accumulate")
        return ThresholdSuggestion(match_threshold=match_t, legitimacy_threshold=legit_t, notes=notes)

    # Match threshold tuning
    above_c, above_n = _conversion_above(jobs, "match_score", DEFAULT_MATCH_THRESHOLD)
    below_c, below_n = _conversion_below(jobs, "match_score", DEFAULT_MATCH_THRESHOLD)
    above_rate = above_c / above_n if above_n > 0 else 0
    below_rate = below_c / below_n if below_n > 0 else 0

    if below_n >= 5 and above_rate > below_rate * 1.5:
        match_t = min(0.85, DEFAULT_MATCH_THRESHOLD + 0.05)
        notes.append(
            f"low-match jobs converted {below_rate:.0%} vs {above_rate:.0%} for high-match → "
            f"raising match threshold to {match_t:.2f}"
        )
    elif below_n >= 5 and abs(above_rate - below_rate) < 0.05:
        match_t = max(0.50, DEFAULT_MATCH_THRESHOLD - 0.05)
        notes.append(
            f"match score not predictive of conversion ({above_rate:.0%} vs {below_rate:.0%}) → "
            f"lowering threshold to {match_t:.2f} to widen the net"
        )

    # Legitimacy threshold tuning (similar logic)
    above_c, above_n = _conversion_above(jobs, "legitimacy_score", DEFAULT_LEGITIMACY_THRESHOLD)
    below_c, below_n = _conversion_below(jobs, "legitimacy_score", DEFAULT_LEGITIMACY_THRESHOLD)
    above_rate = above_c / above_n if above_n > 0 else 0
    below_rate = below_c / below_n if below_n > 0 else 0

    if below_n >= 5 and above_rate > below_rate * 1.5:
        legit_t = min(0.95, DEFAULT_LEGITIMACY_THRESHOLD + 0.05)
        notes.append(f"raising legitimacy threshold to {legit_t:.2f} (low-legitimacy jobs underperformed)")
    elif below_n >= 5 and abs(above_rate - below_rate) < 0.05:
        legit_t = max(0.60, DEFAULT_LEGITIMACY_THRESHOLD - 0.05)
        notes.append(f"lowering legitimacy threshold to {legit_t:.2f} (no signal in current data)")

    return ThresholdSuggestion(
        match_threshold=round(match_t, 2),
        legitimacy_threshold=round(legit_t, 2),
        notes=notes,
    )
