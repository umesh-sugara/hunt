from __future__ import annotations

from hunt.embed.fastembed import embed_one
from hunt.persona.models import PersonaIn


def persona_text(persona: PersonaIn) -> str:
    """Compose a single text blob describing the persona for embedding."""
    parts: list[str] = []
    if persona.headline:
        parts.append(persona.headline)
    if persona.summary:
        parts.append(persona.summary)
    if persona.skills:
        parts.append("Skills: " + ", ".join(s.name for s in persona.skills))
    for e in persona.experiences:
        parts.append(f"{e.title} at {e.company}. {e.description or ''}".strip())
    for pr in persona.projects:
        parts.append(f"Project {pr.name}: {pr.description or ''}".strip())
    return "\n".join(parts)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    # both inputs are unit vectors from fastembed → cosine == dot
    return max(-1.0, min(1.0, dot))


def score_match(persona: PersonaIn, jd_text: str) -> float:
    p_vec = embed_one(persona_text(persona))
    j_vec = embed_one(jd_text)
    cos = _cosine(p_vec, j_vec)
    return (cos + 1.0) / 2.0  # rescale [-1,1] -> [0,1]
