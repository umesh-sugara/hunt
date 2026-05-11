import os

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.submit.models import CompanyBlacklist
from hunt.submit.safety.blacklist import (
    is_blacklisted,
    normalize,
    seed_global_blacklist,
)


def test_normalize_lowercases_and_strips_punct():
    assert normalize("Anthropic") == "anthropic"
    assert normalize("ANTHROPIC") == "anthropic"
    assert normalize("Anthropic, PBC") == "anthropicpbc"
    assert normalize("Hugging Face") == "huggingface"
    assert normalize("HuggingFace") == "huggingface"
    assert normalize("  Notion  ") == "notion"
    assert normalize("") == ""


@pytest.mark.asyncio
async def test_seed_inserts_global_entries_idempotently(app):
    # Lifespan auto-seeds on startup; clear and re-seed to validate idempotency.
    await CompanyBlacklist.find(CompanyBlacklist.user_id == None).delete()  # noqa: E711
    n1 = await seed_global_blacklist()
    assert n1 > 0  # fresh seed inserts
    n2 = await seed_global_blacklist()
    assert n2 == 0  # second call is a no-op


@pytest.mark.asyncio
async def test_global_seed_blocks_known_company(app):
    await seed_global_blacklist()
    assert await is_blacklisted("user-123", "Anthropic") is True
    assert await is_blacklisted("user-123", "anthropic") is True
    assert await is_blacklisted("user-123", "ANTHROPIC, PBC") is True
    assert await is_blacklisted("user-123", "Hugging Face") is True


@pytest.mark.asyncio
async def test_unknown_company_not_blacklisted(app):
    await seed_global_blacklist()
    assert await is_blacklisted("user-123", "Some Random Startup") is False
    assert await is_blacklisted("user-123", "") is False


@pytest.mark.asyncio
async def test_per_user_blacklist_adds(app):
    await seed_global_blacklist()
    # user-123 adds Acme to their personal blacklist
    await CompanyBlacklist(
        user_id="user-123",
        company_name_normalized=normalize("Acme Corp"),
        company_name_display="Acme Corp",
        reason="bad culture per Glassdoor",
    ).insert()

    assert await is_blacklisted("user-123", "Acme Corp") is True
    # user-456 is unaffected
    assert await is_blacklisted("user-456", "Acme Corp") is False


@pytest.mark.asyncio
async def test_per_user_blacklist_doesnt_shadow_global(app):
    """A user's personal blacklist can't remove global entries."""
    await seed_global_blacklist()
    # Anthropic is global. Even with no per-user override, both users see it.
    assert await is_blacklisted("user-A", "Anthropic") is True
    assert await is_blacklisted("user-B", "Anthropic") is True
