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
        request_options={"timeout": 60, "retry": None},
    )
    text = resp.text.strip()
    return json.loads(text)


def extract_json_deep(system_prompt: str, user_content: str, max_tokens: int = 4096,
                      temperature: float = 0.4) -> dict[str, Any]:
    """Heavy LLM call via Gemini DEEP model. Used for tailor / critic / extraction."""
    _ensure_configured()
    settings = get_settings()
    # Gemini does not have a separate "system" role — concat into the prompt:
    full_prompt = f"{system_prompt}\n\n---\n\n{user_content}"
    model = genai.GenerativeModel(settings.gemini_model_deep)
    resp = model.generate_content(
        full_prompt,
        generation_config={
            "response_mime_type": "application/json",
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        },
        request_options={"timeout": 60, "retry": None},
    )
    text = resp.text.strip()
    # Gemini occasionally wraps JSON in ``` fences despite response_mime_type — strip them.
    if text.startswith("```"):
        first_nl = text.find("\n")
        if first_nl != -1:
            text = text[first_nl + 1:]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return json.loads(text)
