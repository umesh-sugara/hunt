from __future__ import annotations

import json
from typing import Any

import google.generativeai as genai

from hunt.config import get_settings


_configured = False


def _ensure_configured() -> None:
    global _configured
    if _configured:
        return
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    genai.configure(api_key=settings.gemini_api_key)
    _configured = True


def extract_json_fast(prompt: str) -> dict[str, Any]:
    """Cheap call to Gemini Flash for classification / quick scoring."""
    _ensure_configured()
    settings = get_settings()
    model = genai.GenerativeModel(settings.gemini_model_fast)
    resp = model.generate_content(
        prompt,
        generation_config={"response_mime_type": "application/json", "temperature": 0.0},
    )
    text = resp.text.strip()
    return json.loads(text)
