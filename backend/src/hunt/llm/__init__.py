"""LLM client wrappers."""

import asyncio
from typing import Any

from hunt.llm.gemini import extract_json_deep as _gemini_deep, extract_json_fast as _gemini_fast


async def extract_json(
    *,
    system_prompt: str,
    user_content: str,
    cache_system: bool = True,  # accepted for backward-compat; ignored on Gemini
    max_tokens: int = 4096,
    temperature: float | None = None,  # None = provider default (0.4); the critic asks for <= 0.2
) -> dict[str, Any]:
    """Heavy LLM call. Routes to Gemini DEEP by default. Async wrapper around sync SDK."""
    extra = {} if temperature is None else {"temperature": temperature}
    return await asyncio.to_thread(_gemini_deep, system_prompt, user_content, max_tokens, **extra)
