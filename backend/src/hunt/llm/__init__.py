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
    """Heavy LLM call. Gemini DEEP first; when Gemini is out of quota or down, the call goes to the
    fallback (the Claude Code file bridge if LLM_BRIDGE_DIR is set, else Ollama if OLLAMA_MODEL is set,
    else Claude if ANTHROPIC_API_KEY is set), and Gemini rests for ten minutes before it is tried again."""
    global _gemini_resting_until
    settings = get_settings()
    fallback = bool(settings.llm_bridge_dir or settings.ollama_model or settings.anthropic_api_key)
    if not (fallback and time.monotonic() < _gemini_resting_until):
        extra = {} if temperature is None else {"temperature": temperature}
        try:
            return await asyncio.to_thread(_gemini_deep, system_prompt, user_content, max_tokens, **extra)
        except Exception as exc:
            if not fallback or type(exc).__name__ not in _GEMINI_LIMIT_ERRORS:
                raise
            _gemini_resting_until = time.monotonic() + _GEMINI_COOLDOWN_SECONDS
            log.warning("llm_fallback", error=type(exc).__name__,
                        to="bridge" if settings.llm_bridge_dir else "ollama" if settings.ollama_model else "anthropic")
    if settings.llm_bridge_dir:
        return await _bridge_json(system_prompt, user_content, max_tokens, 0.4 if temperature is None else temperature)
    if settings.ollama_model:
        return await _ollama_json(system_prompt, user_content, max_tokens, 0.4 if temperature is None else temperature)
    from hunt.llm import anthropic as _anthropic
    return await _anthropic.extract_json(system_prompt=system_prompt, user_content=user_content,
                                         cache_system=cache_system, max_tokens=max_tokens, temperature=temperature)


async def _ollama_json(system_prompt: str, user_content: str, max_tokens: int, temperature: float) -> dict[str, Any]:
    """JSON-mode chat against Ollama (local GPU or an Ollama-cloud model); thinking off for speed."""
    import json

    import httpx
    settings = get_settings()
    async with httpx.AsyncClient(timeout=600) as client:
        resp = await client.post(f"{settings.ollama_url.rstrip('/')}/api/chat", json={
            "model": settings.ollama_model, "stream": False, "think": False, "format": "json",
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_content}],
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 16384},
        })
        resp.raise_for_status()
    return json.loads(resp.json()["message"]["content"])


class LLMBridgeTimeout(Exception):
    """No Claude Code session answered a bridge request in time; callers treat it like a quota limit."""


_BRIDGE_POLL_SECONDS = 2.0


async def _bridge_json(system_prompt: str, user_content: str, max_tokens: int, temperature: float) -> dict[str, Any]:
    """Hand the call to a Claude Code session through files: write <id>.req.json into LLM_BRIDGE_DIR, then
    wait for <id>.resp.json holding the JSON answer. A response that does not parse yet is treated as still
    being written. On timeout the request is withdrawn and LLMBridgeTimeout is raised."""
    import json
    import os
    import uuid
    from pathlib import Path

    settings = get_settings()
    queue = Path(settings.llm_bridge_dir)
    queue.mkdir(parents=True, exist_ok=True)
    for orphan in queue.glob("*.resp.json"):  # answers that arrived after their request timed out
        try:
            if time.time() - orphan.stat().st_mtime > 3600:
                orphan.unlink()
        except OSError:
            pass
    rid = f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    req, resp = queue / f"{rid}.req.json", queue / f"{rid}.resp.json"
    tmp = queue / f"{rid}.req.tmp"
    tmp.write_text(json.dumps({"id": rid, "system_prompt": system_prompt, "user_content": user_content,
                               "max_tokens": max_tokens, "temperature": temperature}), encoding="utf-8")
    os.replace(tmp, req)  # the session never sees a half-written request
    log.info("llm_bridge_request", id=rid)
    deadline = time.monotonic() + settings.llm_bridge_timeout_seconds
    try:
        while time.monotonic() < deadline:
            if resp.exists():
                try:
                    answer = json.loads(resp.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                    answer = None
                if isinstance(answer, dict):
                    log.info("llm_bridge_answered", id=rid)
                    return answer
            await asyncio.sleep(_BRIDGE_POLL_SECONDS)
        raise LLMBridgeTimeout(rid)
    finally:
        for f in (req, resp):
            try:
                f.unlink(missing_ok=True)
            except OSError as exc:  # Windows: the session may still hold the file open
                log.warning("llm_bridge_cleanup_failed", file=f.name, error=type(exc).__name__)
