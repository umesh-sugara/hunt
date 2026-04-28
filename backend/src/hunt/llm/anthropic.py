"""Anthropic SDK wrapper — currently unused.

LLM calls default to Gemini via hunt.llm.extract_json. This module is kept for
optional Anthropic fallback, e.g. higher-quality runs when ANTHROPIC_API_KEY
is set. To re-enable, route hunt.llm.__init__:extract_json through this module
based on settings.anthropic_api_key presence.
"""

import json
from typing import Any

from anthropic import AsyncAnthropic

from hunt.config import get_settings
from hunt.logging import log


_client: AsyncAnthropic | None = None


def get_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        _client = AsyncAnthropic(api_key=settings.anthropic_api_key)
    return _client


async def extract_json(
    *,
    system_prompt: str,
    user_content: str,
    cache_system: bool = True,
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """Call Claude with prompt caching on the system prompt and parse JSON output."""
    settings = get_settings()
    client = get_client()
    msg = await client.messages.create(
        model=settings.anthropic_model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}]
        if cache_system
        else system_prompt,
        messages=[{"role": "user", "content": user_content}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text")
    log.info("llm_extract_complete", input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens)
    return _coerce_json(text)


def _coerce_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Strip ``` fences if Claude returned a code block
    if text.startswith("```"):
        first_nl = text.find("\n")
        if first_nl != -1:
            text = text[first_nl + 1 :]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return json.loads(text)
