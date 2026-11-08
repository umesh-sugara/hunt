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



# Ledger dedup (2026-11-08): jobs already applied to outside HUNT (ledger.csv) are never re-applied.
_LEDGER_HEAD = "date,contact,company,role,channel,direction,message_summary,status,next_followup,notes\n"


def _ledger(tmp_path, rows):
    path = tmp_path / "ledger.csv"
    path.write_text(_LEDGER_HEAD + "".join(rows), encoding="utf-8")
    return path


@pytest.mark.parametrize("company,title,expected", [
    ("Acme AI", "GenAI Engineer", True),                       # same company, same role
    ("Acme AI, Inc.", "GenAI Engineer - Bengaluru", True),     # suffixes on either side
    ("acme ai", "genai engineer (Req 42)", True),               # case and requisition ids
    ("Acme AI", "Data Analyst", False),                         # same company, other role
    ("Other Co", "GenAI Engineer", False),                      # other company, same role
    ("Deloitte", "AI Engineer", True),                          # '(via ...)' on the ledger side
    ("Beta Labs", "ML Engineer", False),                        # only a referral message: not applied
    ("Gamma", "Engineer", False),                               # one shared word is not the same role
    ("", "GenAI Engineer", False),
])
def test_applied_in_ledger(tmp_path, company, title, expected):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = _ledger(tmp_path, [
        '2026-11-05,,Acme AI,GenAI Engineer,greenhouse,outbound,,submitted,,\n',
        '2026-10-01,,Deloitte (via Impetus),"AI Engineer - Consultant - PAN India",Gmail,outbound,,rejected,,\n',
        '2026-10-02,Jane,Beta Labs,ML Engineer,LinkedIn DM,outbound,,referral-requested,,\n',
        '2026-10-03,,Gamma,Platform Engineer,ashby,outbound,,submitted,,\n',
    ])
    assert applied_in_ledger(company, title, path=path) is expected


def test_applied_in_ledger_missing_file_is_empty(tmp_path):
    from hunt.submit.safety.blacklist import applied_in_ledger
    assert applied_in_ledger("Acme AI", "GenAI Engineer", path=tmp_path / "nope.csv") is False


def test_applied_in_ledger_rereads_after_the_file_changes(tmp_path):
    import os as _os
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = _ledger(tmp_path, [])
    assert applied_in_ledger("Acme AI", "GenAI Engineer", path=path) is False
    path.write_text(_LEDGER_HEAD + '2026-11-08,,Acme AI,GenAI Engineer,ashby,outbound,,submitted,,\n', encoding="utf-8")
    stat = path.stat()
    _os.utime(path, (stat.st_atime, stat.st_mtime + 5))
    assert applied_in_ledger("Acme AI", "GenAI Engineer", path=path) is True



# Review fixes (2026-11-08): legal suffixes, title synonyms, word-boundary company match, never raise.
@pytest.mark.parametrize("ledger_company,ledger_role,company,title,expected", [
    ("Droisys India Pvt Ltd", "Software Engineer (Agentic ai and Python)", "Droisys, Inc.", "Software Engineer (Agentic AI and Python)", True),
    ("Clock Edge Technologies Pvt Lt", "GEN AI Engineer", "Clock Edge Technologies Private Limited", "Gen AI Engineer", True),
    ("Sutra.AI", "AI Engineer", "Sutra", "AI Engineer", True),
    ("Dailoqa", "Sr.AI Engineer", "Dailoqa", "Senior AI Engineer", True),
    ("Nykaa", "Machine Learning Engineer II", "Nykaa", "ML Engineer 2", True),
    ("Simfluent", "AI Engineer", "Simfluent", "Artificial Intelligence Engineer", True),
    ("Acme", "Generative AI Engineer", "Acme", "GenAI Engineer", True),
    ("Meta", "Machine Learning Engineer", "Metabase", "Machine Learning Engineer", False),
    ("Mercer", "AI Engineer", "Mercer Mettl", "AI Engineer", False),
    ("Acme", "Software Engineer III", "Acme", "Software Engineer II", False),
])
def test_applied_in_ledger_normalizes_names(tmp_path, ledger_company, ledger_role, company, title, expected):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = _ledger(tmp_path, [f'2026-11-01,,"{ledger_company}","{ledger_role}",ashby,outbound,,submitted,,\n'])
    assert applied_in_ledger(company, title, path=path) is expected


def test_applied_in_ledger_unreadable_file_never_raises(tmp_path):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = tmp_path / "ledger.csv"
    path.write_bytes(_LEDGER_HEAD.encode() + b'2026-11-01,,Acme \xff\xfe,GenAI Engineer,ashby,outbound,,submitted,,\n')
    assert applied_in_ledger("Other", "GenAI Engineer", path=path) is False


def test_applied_in_ledger_reads_a_bom(tmp_path):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = tmp_path / "ledger.csv"
    path.write_text("﻿" + _LEDGER_HEAD + "2026-11-01,,Acme,GenAI Engineer,ashby,outbound,,submitted,,\n", encoding="utf-8")
    assert applied_in_ledger("Acme", "GenAI Engineer", path=path) is True



# Re-review fixes (2026-11-08): bracket aliases, board spellings, hyphen titles; different roles stay new.
@pytest.mark.parametrize("ledger_company,ledger_role,company,title,expected", [
    ("Optum (UnitedHealth Group)", "AI/ML Engineer (Taleo 2370168)", "UnitedHealth Group", "AI/ML Engineer", True),
    ("PW (PhysicsWallah)", "Staff AI/ML Engineer", "PhysicsWallah", "Staff AI/ML Engineer", True),
    ("UnitedHealth/Optum", "AI Engineer", "Optum", "AI Engineer", True),
    ("Deloitte (via Impetus)", "AI Engineer", "Impetus", "AI Engineer", False),
    ("HCLTech", "AI Engineer", "HCL Technologies Limited", "AI Engineer", True),
    ("HCLSoftware", "Agentic AI Engineer", "HCL Software", "Agentic AI Engineer", True),
    ("EXL", "AI/ML Engineer", "EXL Services Pvt Ltd", "AI/ML Engineer", True),
    ("EaseMyTrip.com", "Generative AI Engineer", "EaseMyTrip", "GenAI Engineer", True),
    ("Clock Edge Technologies Pvt Lt", "GEN AI", "Clock Edge Technologies Private Limited", "Gen AI Engineer", True),
    ("Sasken Technologies", "Gen AI Engineer", "Sasken Technologies", "Gen-AI Engineer", True),
    ("Acme", "AI/ML Engineer", "Acme", "AIML Engineer", True),
    ("Acme", "Machine-Learning Engineer", "Acme", "Machine Learning Engineer", True),
    ("Tech Mahindra", "AI Engineer", "Mahindra", "AI Engineer", False),
    ("Acme", "Software Engineer (Frontend)", "Acme", "Software Engineer (Backend)", False),
    ("Initech", "Software Engineer", "Initech", "Staff Software Engineer", False),
    ("Initech", "Software Engineer", "Initech", "Software Engineer Intern", False),
    ("Globex", "Machine Learning Engineer", "Globex", "Principal Machine Learning Engineer", False),
    ("Globex", "Engineer", "Globex", "Engineer", True),
    ("Globex", "Engineer", "Globex", "Data Engineer", False),
])
def test_applied_in_ledger_rereview(tmp_path, ledger_company, ledger_role, company, title, expected):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = _ledger(tmp_path, [f'2026-11-01,,"{ledger_company}","{ledger_role}",ashby,outbound,,submitted,,\n'])
    assert applied_in_ledger(company, title, path=path) is expected



# Second re-review (2026-11-08).
@pytest.mark.parametrize("ledger_company,ledger_role,status,company,title,expected", [
    ("Arrise Solutions (India) Pvt. Ltd.", "ML Engineer", "submitted", "Wipro (India)", "ML Engineer", False),
    ("Acme (Remote)", "ML Engineer", "submitted", "Zeta (Remote)", "ML Engineer", False),
    ("Pure Storage (Everpure)", "Senior AI Engineer", "pending-code", "Pure Storage", "Senior AI Engineer", False),
    ("Acme", "AI Engineer", "reply-sent", "Acme", "AI Engineer", False),
    ("Acme", "AI Engineer", "unknown", "Acme", "AI Engineer", True),
    ("Scale AI", "Applied AI Engineer", "submitted", "Scaleai", "Applied AI Engineer", True),
    ("Smallest.ai", "AI Engineer", "submitted", "Smallestai", "AI Engineer", True),
    ("Adobe", "SDE -2 (R169874)", "submitted", "Adobe", "SDE2", True),
    ("Glance", "SDE II - Gen Ai", "submitted", "Glance", "SDE2 - GenAI", True),
    ("UST Global", "ML Engineer I", "submitted", "UST", "ML Engineer 1", True),
    ("Straive", "AI Engineer / Senior AI Engineer", "submitted", "Straive", "AI Engineer", True),
    ("Straive", "AI Engineer / Senior AI Engineer", "submitted", "Straive", "Senior AI Engineer", True),
    ("Adobe", "Machine Learning Engineer (R170864)", "submitted", "Adobe", "Machine Learning Engineer, Firefly", False),
    ("EXL", "Generative AI", "submitted", "EXL Service", "GenAI Data Scientist", False),
    ("Acme", "AI Engineer - Consultant - PAN India", "submitted", "Acme", "AI Engineer", True),
    ("Acme", "GenAI Engineer", "submitted", "Acme", "GenAI Engineer - Bengaluru (Hybrid)", True),
])
def test_applied_in_ledger_second_rereview(tmp_path, ledger_company, ledger_role, status, company, title, expected):
    from hunt.submit.safety.blacklist import applied_in_ledger
    path = _ledger(tmp_path, [f'2026-11-01,,"{ledger_company}","{ledger_role}",ashby,outbound,,{status},,\n'])
    assert applied_in_ledger(company, title, path=path) is expected


def test_default_ledger_path_finds_the_container_data_dir(tmp_path, monkeypatch):
    from hunt.submit.safety import blacklist
    ledger = tmp_path / "data" / "outreach" / "ledger.csv"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(_LEDGER_HEAD, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(blacklist, "_REPO_LEDGER", tmp_path / "missing" / "ledger.csv")
    assert blacklist.default_ledger_path() == ledger
