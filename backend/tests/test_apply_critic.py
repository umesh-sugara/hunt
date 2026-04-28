import os
from unittest.mock import AsyncMock, patch

import pytest

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")
os.environ.setdefault("ANTHROPIC_API_KEY", "fake-for-tests")

from hunt.apply.critic import critique
from hunt.apply.models import ResumeBlock, TailoredResume
from hunt.apply.tailor import TailorOutput


def _artifact() -> TailorOutput:
    return TailorOutput(
        resume=TailoredResume(
            full_name="Alice", headline="Engineer",
            summary="Engineer.", blocks=[ResumeBlock(heading="Skills", bullets=["Python"])],
        ),
        cover_letter="Dear hiring manager, I am keen on this role.",
    )


@pytest.mark.asyncio
async def test_critic_pass_on_strong_match():
    fake = {"verdict": "pass", "score": 0.91, "issues": []}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "pass"
    assert v.score == 0.91


@pytest.mark.asyncio
async def test_critic_revise_with_issues():
    fake = {"verdict": "revise", "score": 0.65, "issues": ["summary too generic", "missing JD keywords"]}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "revise"
    assert "missing JD keywords" in v.issues


@pytest.mark.asyncio
async def test_critic_block_rejects_application():
    fake = {"verdict": "block", "score": 0.20, "issues": ["fabricated experience"]}
    with patch("hunt.apply.critic.extract_json", new=AsyncMock(return_value=fake)):
        v = await critique(artifact=_artifact(), jd_title="Engineer", jd_description="Python role")
    assert v.verdict == "block"
    assert v.score < 0.5
