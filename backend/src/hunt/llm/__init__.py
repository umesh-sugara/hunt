"""LLM client wrappers."""

import asyncio
import time
from typing import Any

from hunt.config import get_settings
from hunt.llm.gemini import extract_json_deep as _gemini_deep, extract_json_fast as _gemini_fast
from hunt.logging import log

# Gemini errors that mean "no capacity right now", not "bad request".
_GEMINI_LIMIT_ERRORS = {"ResourceExhausted", "ServiceUnavailable", "TooManyRequests", "DeadlineExceeded",
                        "InternalServerError"}
_GEMINI_COOLDOWN_SECONDS = 600
_gemini_resting_until = 0.0


async def extract_json(
    *,
    system_prompt: str,
    user_content: str,
    cache_system: bool = True,  # used by the Anthropic fallback; ignored on Gemini
    max_tokens: int = 4096,
    temperature: float | None = None,  # None = provider default (0.4); the critic asks for <= 0.2
) -> dict[str, Any]:
    """Heavy LLM call. Gemini DEEP first; when Gemini is out of quota or down and ANTHROPIC_API_KEY is
    set, the call goes to Claude instead, and Gemini rests for ten minutes before it is tried again."""
    global _gemini_resting_until
    fallback = bool(get_settings().anthropic_api_key)
    if not (fallback and time.monotonic() < _gemini_resting_until):
        extra = {} if temperature is None else {"temperature": temperature}
        try:
            return await asyncio.to_thread(_gemini_deep, system_prompt, user_content, max_tokens, **extra)
        except Exception as exc:
            if not fallback or type(exc).__name__ not in _GEMINI_LIMIT_ERRORS:
                raise
            _gemini_resting_until = time.monotonic() + _GEMINI_COOLDOWN_SECONDS
            log.warning("llm_fallback_to_anthropic", error=type(exc).__name__)
    from hunt.llm import anthropic as _anthropic
    return await _anthropic.extract_json(system_prompt=system_prompt, user_content=user_content,
                                         cache_system=cache_system, max_tokens=max_tokens, temperature=temperature)
