"""Daily submission orchestrator.

Runs once per day (or on-demand via /submit/run). Pulls top-ranked shortlisted
jobs, gates each through safety rails, tailors via SP-3 flow, then routes the
artifact to the appropriate platform submitter.

Order of operations is tuned to minimize wasted work:
  1. kill_switch check (cheapest, sync I/O)
  2. active_hours check (no I/O)
  3. platform supported (no I/O)
  4. blacklist check (Mongo read)
  5. rate-limit reservation (Mongo atomic increment — pre-tailor so we don't
     waste an LLM call when at cap)
  6. tailor_with_critic (expensive — Anthropic calls)
  7. tier_router gates on critic verdict (≥0.80 required)
  8. review gate: a review-first platform parks the packet for approval
     (submit/review.py); a trusted platform continues
  9. Playwright session + platform submitter (the slow part)
 10. persist Application + emit events
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from pymongo.errors import DuplicateKeyError

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from hunt.apply.orchestrator import blocking_human_flag, tailor_with_critic
from hunt.apply.tailor import persona_total_years
from hunt.apply.pdf import ensure_resume_pdf
from hunt.cockpit.bus import event_bus
from hunt.jobs.models import Job
from hunt.logging import log
from hunt.persona.repo import PersonaRepo
from hunt.submit.models import Application, SubmitStatus, SubmitTier
from hunt.submit.platforms.foundit import FounditSubmitter
from hunt.submit.platforms.indeed import IndeedSubmitter
from hunt.submit.platforms.linkedin import LinkedInEasyApplySubmitter
from hunt.submit.platforms.naukri import NaukriSubmitter
from hunt.submit.platforms.wellfound import WellfoundSubmitter
from hunt.submit.platforms import GreenhouseSubmitter, LeverSubmitter, AshbySubmitter, WorkdaySubmitter, hosted_ats_platform
from hunt.submit.playwright_session import PlaywrightSession, cookies_unavailable_reason, human_delay
from hunt.submit.review import (
    TRUSTED_AUTO,
    already_reviewed,
    get_owned,
    platform_phase,
    record_packet,
)
from hunt.submit.safety import rate_limiter
from hunt.submit.safety.blacklist import applied_in_ledger, is_blacklisted
from hunt.submit.safety.kill_switch import is_killed
from hunt.submit.safety.scheduler import is_active
from hunt.submit import tier_router as _tier_router
from hunt.submit.tier_router import SUBMIT_GATE_SCORE, level_mismatch_reason

if TYPE_CHECKING:
    from hunt.submit.platforms.base import PlatformSubmitter


# Platform registry. Each name maps to a submitter class.
SUBMITTER_REGISTRY: dict[str, type["PlatformSubmitter"]] = {
    "workday": WorkdaySubmitter,
    "greenhouse": GreenhouseSubmitter,
    "lever": LeverSubmitter,
    "ashby": AshbySubmitter,
    "naukri": NaukriSubmitter,
    "indeed": IndeedSubmitter,
    "wellfound": WellfoundSubmitter,
    "foundit": FounditSubmitter,
    "linkedin": LinkedInEasyApplySubmitter,  # alias from job sources
    "linkedin_easy_apply": LinkedInEasyApplySubmitter,
}


def disabled_platforms() -> set[str]:
    """Platforms switched off by SUBMIT_DISABLED_PLATFORMS."""
    from hunt.config import get_settings
    names = {name.strip().lower() for name in get_settings().submit_disabled_platforms.split(",") if name.strip()}
    if "linkedin" in names or "linkedin_easy_apply" in names:
        names |= {"linkedin", "linkedin_easy_apply"}
    return names


def get_submitter(platform: str | None) -> type["PlatformSubmitter"] | None:
    """The submitter for a platform, or None when there is none or it is switched off."""
    if platform is None or platform in disabled_platforms():
        return None
    return SUBMITTER_REGISTRY.get(platform)


def _persona_years(user_id: str) -> float | None:
    """Persona total years for the level-gate reason text; never blocks the run if the persona is unavailable."""
    try:
        return persona_total_years(PersonaRepo(user_id).fetch())
    except Exception:  # noqa: BLE001 — the gate itself does not depend on this number
        return None


def resolve_submit_platform(source: str, url: str) -> str | None:
    """Resolve submission destination while retaining discovery provenance."""
    from urllib.parse import urlsplit

    if not isinstance(url, str) or any(ord(c) < 32 or ord(c) == 127 for c in url):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        _ = parsed.port  # validate malformed ports too
        if parsed.scheme not in ("http", "https") or not host or parsed.username is not None or parsed.password is not None:
            return None
    except ValueError:
        return None
    platform = (source or "").strip().lower()
    hosted = hosted_ats_platform(url)
    if hosted:
        return hosted if platform not in ('greenhouse', 'lever', 'ashby', 'workday') or platform == hosted else None
    if platform in ('greenhouse', 'lever', 'ashby', 'workday'):
        return None
    if platform in SUBMITTER_REGISTRY:
        return "linkedin_easy_apply" if platform == "linkedin" else platform
    domains = {
        "linkedin.com": "linkedin_easy_apply", "naukri.com": "naukri",
        "indeed.com": "indeed", "wellfound.com": "wellfound", "foundit.in": "foundit",
    }
    host = host.lower()
    for domain, destination in domains.items():
        if host == domain or host.endswith("." + domain):
            return destination
    return None


# --- URL pre-resolution for hosted ATS (Greenhouse gh_jid links, grnh.se short links) -------------------
# hosted_ats_platform() is exact-host only and stays the final authority; these helpers only turn a
# company-site or short link into the hosted URL when we can prove it. Nothing is persisted.
_GH_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_COMPANY_SUFFIXES = {"inc", "llc", "ltd", "limited", "corp", "corporation", "co", "gmbh", "pvt", "plc"}
_URL_PROBE_TIMEOUT = 5.0
_URL_PROBE_DEADLINE = 10.0   # the whole probe, however many requests it makes
_MAX_SHORTLINK_REDIRECTS = 3
_MAX_PROBE_BODY = 2_000_000
_TITLE_OVERLAP_MIN = 0.8
# (url, title, company) -> resolved url (definite answers only): the verdict depends on the job, not just the URL
_URL_RESOLUTION_CACHE: dict[tuple[str, str, str], str] = {}
_URL_RESOLUTION_CACHE_MAX = 5000
# Inconclusive probes (outage, rate limit, timeout) are remembered briefly so a boards-api outage costs one probe per
# job per window instead of up to _URL_PROBE_DEADLINE per candidate per cycle. Never a verdict: expires on its own.
_URL_NEGATIVE_TTL = 60.0
_URL_NEGATIVE_CACHE: dict[tuple[str, str, str], float] = {}   # key -> monotonic expiry
_url_clock = time.monotonic                                   # injectable for tests


def _negative_cached(cache_key) -> bool:
    expiry = _URL_NEGATIVE_CACHE.get(cache_key)
    if expiry is None:
        return False
    if _url_clock() < expiry:
        return True
    _URL_NEGATIVE_CACHE.pop(cache_key, None)
    return False


def _resolution_key(job, url: str) -> tuple[str, str, str]:
    return url, _norm_text(getattr(job, "title", "") or ""), _norm_text(getattr(job, "company", "") or "")


_MAX_CANDIDATE_PAGES = 10   # bounds the cookie-skip over-fetch in run_daily_submits


def rewrite_gh_jid_url(url: str, slug: str) -> str | None:
    """Pure: the hosted Greenhouse URL for a link carrying gh_jid=<digits> on board `slug`, else None."""
    if not isinstance(slug, str) or not _GH_SLUG_RE.fullmatch(slug):
        return None
    try:
        values = parse_qs(urlsplit(url).query).get("gh_jid") or []
    except ValueError:
        return None
    job_id = values[0] if values else ""
    if not (job_id.isascii() and job_id.isdigit()):
        return None
    return f"https://job-boards.greenhouse.io/{slug}/jobs/{job_id}"


def greenhouse_slug_candidate(company: str) -> str | None:
    """Pure: the likeliest Greenhouse board token for a company name ("Acme, Inc." -> "acme")."""
    words = [w for w in re.split(r"[^a-z0-9]+", (company or "").lower()) if w]
    while len(words) > 1 and words[-1] in _COMPANY_SUFFIXES:
        words.pop()
    slug = "".join(words)
    return slug if slug and _GH_SLUG_RE.fullmatch(slug) else None


def _norm_text(value: str) -> str:
    """casefold, drop punctuation, collapse spaces."""
    return " ".join(re.sub(r"[\W_]+", " ", (value or "").casefold()).split())


def _titles_match(posting_title: str, job_title: str) -> bool:
    """Equal after normalising, or one contiguously contains the other and the shorter is >=80% of the longer
    (by tokens). Anything looser parks the job: a wrong-company posting must never be applied to."""
    a, b = _norm_text(posting_title).split(), _norm_text(job_title).split()
    if not a or not b:
        return False
    if a == b:
        return True
    small, large = (a, b) if len(a) <= len(b) else (b, a)
    if f" {' '.join(small)} " not in f" {' '.join(large)} ":
        return False
    return len(small) / len(large) >= _TITLE_OVERLAP_MIN


def _company_matches(posting_company: str, job_company: str) -> bool:
    """Loose: equal ignoring corporate suffixes and spaces ("Scale AI" == "scaleai"), or one name's words are
    all in the other's ("Acme" in "Acme Robotics")."""
    def words(value: str) -> list[str]:
        out = _norm_text(value).split()
        while len(out) > 1 and out[-1] in _COMPANY_SUFFIXES:
            out.pop()
        return out
    a, b = words(posting_company), words(job_company)
    if not a or not b:
        return False
    if "".join(a) == "".join(b):
        return True
    return set(a) <= set(b) or set(b) <= set(a)


def _posting_matches_job(data, job, job_id: str) -> bool | None:
    """True/False for a decided boards-api answer, None when the answer carries no title to decide on.
    A posting that does not name its company is never accepted: a generic title alone must not route the job
    to another company's board."""
    if not isinstance(data, dict):
        return None
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        return None
    if "id" in data and str(data.get("id")) != job_id:
        return False
    if not _titles_match(title, getattr(job, "title", "") or ""):
        return False
    company = data.get("company_name")
    if not (isinstance(company, str) and company.strip()):
        return False
    return _company_matches(company, getattr(job, "company", "") or "")


_REDIRECT_STATUSES = (301, 302, 303, 307, 308)


async def _probe_submit_url(client, job, url: str, host: str) -> tuple[str, bool]:
    """The network half of preresolve: (resolved url, definite). Bounded by the caller's deadline."""
    from urllib.parse import urljoin

    if host == "grnh.se":
        current = url
        for hop in range(_MAX_SHORTLINK_REDIRECTS + 1):
            async with client.stream("GET", current, follow_redirects=False, timeout=_URL_PROBE_TIMEOUT) as response:
                status = response.status_code
                location = response.headers.get("location")
                final = str(response.url)
            if status in _REDIRECT_STATUSES and location:
                if hop == _MAX_SHORTLINK_REDIRECTS:
                    return url, False                    # redirect chain too long: do not guess
                current = urljoin(final, location)
                nxt = urlsplit(current)
                if nxt.scheme != "https" or not (nxt.hostname == "grnh.se" or hosted_ats_platform(current)):
                    return url, True                     # leaves Greenhouse: not ours to follow or fetch
                continue
            # A 4xx/5xx from the short-link host is a blip, not a verdict: answer again next time.
            if status >= 400:
                return url, False
            return (final, True) if hosted_ats_platform(final) else (url, True)
        return url, False

    slug = greenhouse_slug_candidate(getattr(job, "company", ""))
    candidate = rewrite_gh_jid_url(url, slug or "")
    if candidate is None:
        return url, True
    job_id = candidate.rsplit("/", 1)[1]
    api = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}"
    chunks: list[bytes] = []
    size = 0
    async with client.stream("GET", api, timeout=_URL_PROBE_TIMEOUT) as response:
        status = response.status_code
        if status == 200:
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > _MAX_PROBE_BODY:
                    return url, False                    # oversized: stop reading, never parse or cache
                chunks.append(chunk)
    body = b"".join(chunks)
    if status == 404:
        return url, True
    if status != 200:
        return url, False                                # 429/403/5xx: rate-limit or outage, not "no such job"
    try:
        data = json.loads(body)
    except ValueError:
        return url, False
    verdict = _posting_matches_job(data, job, job_id)
    if verdict is None:
        return url, False
    if not verdict:
        log.info("submit_url_preresolve_posting_mismatch", slug=slug)
        return url, True                                 # a different company's / role's posting: stable verdict
    return candidate, True


async def preresolve_submit_url_checked(job, *, client=None, cached_only: bool = False) -> tuple[str, bool]:
    """(url, definite): the URL to route and submit `job` through, and whether that answer is settled.
    Only a URL that resolve_submit_platform cannot place is probed: a gh_jid link is rewritten to the hosted
    board URL after boards-api answers 200 for the company-derived slug AND the posting's title (and company,
    when given) matches the job; a grnh.se short link is followed (max 3 redirects). The whole probe is
    bounded by _URL_PROBE_DEADLINE. Any doubt or network error returns the original URL with definite False
    (or True for a settled negative); hosted_ats_platform stays the final authority.
    `cached_only` never touches the network: a cache miss on a URL that would need a probe is not definite."""
    url = getattr(job, "url", "") or ""
    if not url or resolve_submit_platform(getattr(job, "source", ""), url) or hosted_ats_platform(url):
        return url, True
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        has_gh_jid = "gh_jid" in parse_qs(parsed.query)
    except ValueError:
        return url, True
    if not (has_gh_jid or (host == "grnh.se" and parsed.scheme == "https")):
        return url, True
    cache_key = _resolution_key(job, url)
    if cache_key in _URL_RESOLUTION_CACHE:
        return _URL_RESOLUTION_CACHE[cache_key], True
    if cached_only or _negative_cached(cache_key):
        return url, False

    import httpx

    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=_URL_PROBE_TIMEOUT, max_redirects=_MAX_SHORTLINK_REDIRECTS)
    try:
        resolved, definite = await asyncio.wait_for(_probe_submit_url(client, job, url, host), _URL_PROBE_DEADLINE)
    except Exception as exc:  # noqa: BLE001 — a probe failure (or the deadline) must never fail the job
        log.warning("submit_url_preresolve_failed", error=type(exc).__name__)
        resolved, definite = url, False
    finally:
        if owns_client:
            await client.aclose()
    if resolved != url and not hosted_ats_platform(resolved):
        resolved = url
    if definite:
        if len(_URL_RESOLUTION_CACHE) >= _URL_RESOLUTION_CACHE_MAX:
            _URL_RESOLUTION_CACHE.clear()
        _URL_RESOLUTION_CACHE[cache_key] = resolved
        _URL_NEGATIVE_CACHE.pop(cache_key, None)
    else:
        if len(_URL_NEGATIVE_CACHE) >= _URL_RESOLUTION_CACHE_MAX:
            _URL_NEGATIVE_CACHE.clear()
        _URL_NEGATIVE_CACHE[cache_key] = _url_clock() + _URL_NEGATIVE_TTL
    return resolved, definite


async def preresolve_submit_url(job, *, client=None, cached_only: bool = False) -> str:
    """The URL to route and submit `job` through (see preresolve_submit_url_checked)."""
    return (await preresolve_submit_url_checked(job, client=client, cached_only=cached_only))[0]


@dataclass
class RunSummary:
    user_id: str
    target_total_today: int
    mode: str = "form_fill_only"
    candidates_considered: int = 0
    submitted: int = 0  # AUTO_SUBMIT mode: actually submitted
    prepared: int = 0  # FORM_FILL_ONLY mode: form filled, awaiting human click
    skipped_blacklist: int = 0
    skipped_duplicate: int = 0  # already applied outside HUNT (outreach ledger)
    skipped_kill_switch: int = 0
    skipped_active_hours: int = 0
    skipped_rate_limit: int = 0
    skipped_critic: int = 0
    provider_limited: bool = False
    skipped_no_submitter: int = 0
    queued_for_review: int = 0  # review-first platform: packet parked for approval
    skipped_in_review: int = 0  # job already has a pending/rejected packet
    skipped_level: int = 0  # level_mismatch: routed to a human, not tailored or submitted
    skipped_cookies_missing: int = 0  # cookie jar missing/stale: skipped before tailoring, nothing settled
    tailor_deferred: int = 0  # tailor returned unparseable LLM output: left queued for a later run
    failed: int = 0
    captcha_paused: set[str] | None = None
    cookies_paused: set[str] | None = None

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "target_total_today": self.target_total_today,
            "mode": self.mode,
            "candidates_considered": self.candidates_considered,
            "submitted": self.submitted,
            "prepared": self.prepared,
            "skipped_blacklist": self.skipped_blacklist,
            "skipped_duplicate": self.skipped_duplicate,
            "skipped_kill_switch": self.skipped_kill_switch,
            "skipped_active_hours": self.skipped_active_hours,
            "skipped_rate_limit": self.skipped_rate_limit,
            "skipped_critic": self.skipped_critic,
            "skipped_no_submitter": self.skipped_no_submitter,
            "queued_for_review": self.queued_for_review,
            "skipped_in_review": self.skipped_in_review,
            "skipped_level": self.skipped_level,
            "skipped_cookies_missing": self.skipped_cookies_missing,
            "tailor_deferred": self.tailor_deferred,
            "failed": self.failed,
            "captcha_paused": sorted(self.captcha_paused or set()),
            "cookies_paused": sorted(self.cookies_paused or set()),
        }

    @property
    def total_completed(self) -> int:
        """Mode-agnostic count: prepared (form-fill) OR submitted (auto)."""
        return self.submitted + self.prepared


async def _flagged_job_ids(user_id: str) -> list:
    """Job ids that already have a NEEDS_HUMAN_REVIEW application: a person owns the decision, so the daily
    loop must not spend candidate-window slots on them."""
    from beanie import PydanticObjectId
    rows = await Application.find(
        Application.user_id == user_id,
        Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
    ).to_list()
    ids = []
    for row in rows:
        try:
            ids.append(PydanticObjectId(row.job_id))
        except Exception:
            continue
    return ids


# LLM provider errors that say "later", never "this job is bad".
_PROVIDER_LIMIT_ERRORS = {"ResourceExhausted", "ServiceUnavailable", "TooManyRequests", "DeadlineExceeded",
                          "RateLimitError", "InternalServerError", "OverloadedError", "APIConnectionError",
                          "LLMBridgeTimeout"}

# A local LLM returning unparseable / schema-invalid output is about that attempt, not the job: leave the
# job queued. Bounded per process so one job that always yields bad output cannot burn every cycle.
_TRANSIENT_TAILOR_ERRORS = {"JSONDecodeError", "ValidationError"}
_TAILOR_DEFER_LIMIT = 3
_TAILOR_DEFER_STREAK_LIMIT = 5   # consecutive deferrals in one run: a systemic schema bug, stop tailoring
_tailor_deferrals: dict[str, int] = {}

# Outcomes a continuous cycle must not retry on its own: they need a person or are final.
_SETTLED_STATUSES = ["blacklisted", "duplicate", "failed", "blocked_by_critic", "captcha", "needs_human_review",
                     "awaiting_review", "ready_for_submit"]


REQUEUED_STATUS = "requeued"  # a blocked_by_critic row released for another attempt; kept for history


async def requeue_blocked_by_critic(user_id: str, since: "datetime") -> int:
    """Make jobs the critic blocked at/after `since` eligible for the next cycle again.

    blocked_by_critic stays settled so a bad job is not retried in a loop; this is the explicit,
    operator-triggered release. The Application row is relabelled (not deleted) so history stays,
    and only rows that provably never submitted anything are touched. Returns the rows changed.
    """
    from datetime import timezone

    since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    result = await Application.get_motor_collection().update_many(
        {"user_id": user_id, "status": SubmitStatus.BLOCKED_BY_CRITIC.value,
         "submission_certainty": "not_submitted", "active_claim": {"$ne": True},
         "attempted_at": {"$gte": since}},
        [{"$set": {"status": REQUEUED_STATUS,
                   "skip_reason": {"$concat": ["requeued:", {"$ifNull": ["$skip_reason", "critic"]}]}}}],
    )
    return result.modified_count


def _human_flag_reason(verdict) -> str | None:
    """Skip reason when the critic flagged a pass for a person, else None. Same rule as
    apply/orchestrator.py (blocking_human_flag): with LEVEL_GATE_ENABLED on any flag blocks; with it off
    (Umesh 2026-11-06: level is a rank signal, not a filter) pure level/seniority/years flags are ignored but
    fabrication/claim-style flags still block, since an automatic answer that could be untrue is never allowed."""
    flag = blocking_human_flag(getattr(verdict, "flags_for_human", None), _tier_router.level_gate_enabled())
    return f"critic_flags_for_human:{flag}" if flag else None


def _in_outreach_ledger(job: Job) -> bool:
    from pathlib import Path

    from hunt.config import get_settings

    configured = get_settings().outreach_ledger_path
    return applied_in_ledger(getattr(job, "company", "") or "", getattr(job, "title", "") or "",
                             path=Path(configured) if configured else None)


async def _attempted_job_ids(user_id: str) -> list:
    """Jobs whose history already blocks a new attempt (held claim, possibly submitted, or a settled
    outcome). Excluding them up front keeps them from eating the candidate window every cycle."""
    from beanie import PydanticObjectId
    raw = await Application.get_motor_collection().distinct("job_id", {
        "user_id": user_id,
        "$or": [{"active_claim": True}, {"submission_certainty": {"$ne": "not_submitted"}},
                {"status": {"$in": _SETTLED_STATUSES}}],
    })
    ids = []
    for value in raw:
        try:
            ids.append(PydanticObjectId(value))
        except Exception:
            continue
    return ids


async def run_daily_submits(
    *,
    user_id: str,
    target_total_today: int = 100,
    prepare_only: bool = False,
    admitted_job_ids: list[str] | None = None,
    guard=None,
) -> RunSummary:
    from beanie import PydanticObjectId
    if prepare_only and admitted_job_ids is None:
        raise ValueError("scheduled preparation requires explicit shortlisted job IDs")
    admitted_ids = None if admitted_job_ids is None else [PydanticObjectId(value) for value in admitted_job_ids]
    from hunt.submit.platforms._shared import current_submit_mode

    mode = current_submit_mode()
    summary = RunSummary(
        user_id=user_id,
        target_total_today=target_total_today,
        mode=mode.value,
    )
    summary.captcha_paused = set()
    summary.cookies_paused = set()
    persona_years = _persona_years(user_id)

    # Gate 0: global kill switch (rechecked per-job too, but early exit if set)
    killed, reason = await is_killed(user_id)
    if killed:
        await event_bus.emit(
            user_id=user_id,
            kind="submit_killed",
            agent="submitter",
            severity="block",
            summary=f"Daily submit halted: {reason}",
            payload={"reason": reason},
        )
        return summary

    # Over-fetch to allow filtering
    query = Job.find(
            Job.user_id == user_id,
            Job.status == "shortlisted",
        )
    if admitted_ids is not None:
        query = query.find({"_id": {"$in": admitted_ids}})
    flagged_ids = await _flagged_job_ids(user_id)
    if not prepare_only:
        flagged_ids = flagged_ids + await _attempted_job_ids(user_id)
    if flagged_ids:
        query = query.find({"_id": {"$nin": flagged_ids}})
    query = query.sort(-Job.rank_score)
    page_size = target_total_today * 3
    page = await query.limit(page_size).to_list()
    summary.candidates_considered = len(page)
    candidates = page

    if not candidates:
        await event_bus.emit(
            user_id=user_id,
            kind="submit_run_empty",
            agent="submitter",
            summary="No shortlisted jobs to submit",
            payload={},
        )
        return summary

    seen_ids: list = []

    async def _scan_candidates():
        """The ranked page, then (only while cookie-less platforms are eating it) further pages, so
        hosted-ATS jobs ranked behind a wall of paused-platform jobs still get considered."""
        nonlocal page
        for _ in range(_MAX_CANDIDATE_PAGES):
            for candidate in page:
                seen_ids.append(candidate.id)
                yield candidate
            if len(page) < page_size or not summary.cookies_paused:
                return
            page = await query.find({"_id": {"$nin": seen_ids}}).limit(page_size).to_list()
            summary.candidates_considered += len(page)
            if not page:
                return

    deferral_streak = 0   # consecutive tailor deferrals in this run
    async for job in _scan_candidates():
        if guard: await guard()
        # Queued packets count toward the target so review-first mode doesn't
        # tailor 3x the day's target in LLM calls.
        if summary.total_completed + summary.queued_for_review >= target_total_today:
            break

        # Recheck kill switch on every iteration (user can flip mid-run)
        killed, reason = await is_killed(user_id)
        if killed:
            summary.skipped_kill_switch += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_killed",
                agent="submitter",
                severity="block",
                summary=f"Halt mid-run: {reason}",
                payload={"reason": reason},
            )
            break

        submit_url = await preresolve_submit_url(job)
        platform = resolve_submit_platform(job.source, submit_url)

        # Submitter must exist and its platform must not be switched off
        submitter_cls = get_submitter(platform)
        if submitter_cls is None:
            summary.skipped_no_submitter += 1
            continue
        submit_platform = getattr(submitter_cls, "platform_name", platform)

        # Skip platforms paused by captcha this run
        if submit_platform in summary.captcha_paused:
            continue

        # Cookie jar missing/stale: skip before any tailoring (65-130s of LLM) and settle nothing, so the
        # job is picked up again once cookies are refreshed. One warning per platform per run.
        # Only a run that will open the browser needs the jar: scheduled preparation and review-first
        # platforms just park the packet.
        needs_browser = not prepare_only and await platform_phase(user_id, submit_platform) == TRUSTED_AUTO
        if needs_browser and submit_platform in summary.cookies_paused:
            summary.skipped_cookies_missing += 1
            continue
        cookie_problem = cookies_unavailable_reason(user_id, submit_platform) if needs_browser else None
        if cookie_problem:
            summary.cookies_paused.add(submit_platform)
            summary.skipped_cookies_missing += 1
            log.warning("submit_cookies_unavailable", user_id=user_id, platform=submit_platform, reason=cookie_problem)
            continue

        # Active hours
        ok, reason = is_active(submit_platform)
        if not ok:
            summary.skipped_active_hours += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_outside_hours",
                agent="submitter",
                summary=f"{submit_platform}: outside active hours",
                payload={"job_id": str(job.id), "platform": submit_platform, "reason": reason},
            )
            continue

        # Blacklist (cheap, pre-tailor)
        if await is_blacklisted(user_id, job.company):
            summary.skipped_blacklist += 1
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=SubmitStatus.BLACKLISTED,
                skip_reason="blacklisted_pending_t3",
            )
            await event_bus.emit(
                user_id=user_id,
                kind="submit_blacklisted",
                agent="submitter",
                summary=f"Blacklist hit: {job.company}",
                payload={"job_id": str(job.id), "company": job.company},
            )
            continue

        # Already applied outside HUNT (outreach ledger): never apply to the same role twice
        if _in_outreach_ledger(job):
            summary.skipped_duplicate += 1
            already = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.DUPLICATE.value,
            )
            if already is not None:
                continue
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=SubmitStatus.DUPLICATE,
                skip_reason="already_applied_ledger",
            )
            continue

        # Level gate (cheap, pre-tailor): above-level roles go to a person, never to the auto path
        level_reason = level_mismatch_reason(job, persona_years)
        if level_reason:
            summary.skipped_level += 1
            already_flagged = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
            )
            if already_flagged is None:
                await _persist_skip(
                    user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                    status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=level_reason,
                )
                await event_bus.emit(
                    user_id=user_id, kind="submit_level_mismatch", agent="submitter", severity="warn",
                    summary=f"Needs your decision: {job.title} @ {job.company} ({level_reason})",
                    payload={"job_id": str(job.id), "reason": level_reason},
                )
            continue

        # Already in the review queue (pending, rejected or sent back for edits)
        if await already_reviewed(user_id, str(job.id)):
            summary.skipped_in_review += 1
            continue

        # Rate-limit reservation (atomic; pre-tailor to avoid wasted LLM cost)
        reservation = await rate_limiter.check_and_reserve(user_id, submit_platform)
        if not reservation.allowed:
            summary.skipped_rate_limit += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_rate_limited",
                agent="submitter",
                severity="warn",
                summary=f"{submit_platform}: {reservation.reason} ({reservation.count_after}/{reservation.cap})",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "used": reservation.count_after,
                    "cap": reservation.cap,
                },
            )
            continue

        # Expensive step: tailor + critic
        await event_bus.emit(
            user_id=user_id,
            kind="submit_attempt",
            agent="submitter",
            summary=f"Preparing {submit_platform} submit for {job.company}",
            payload={"job_id": str(job.id), "platform": submit_platform},
        )

        try:
            artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
            deferral_streak = 0
            if guard: await guard()
        except asyncio.CancelledError:
            await rate_limiter.release(reservation)
            raise
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
                # Quota or outage, not this job's fault: leave the job queued and stop this cycle's
                # tailoring; the next cycle tries again.
                log.warning("submit_paused_provider_limit", user_id=user_id, error=type(exc).__name__)
                summary.provider_limited = True
                break
            if type(exc).__name__ in _TRANSIENT_TAILOR_ERRORS:
                key = f"{user_id}:{job.id}"
                _tailor_deferrals[key] = _tailor_deferrals.get(key, 0) + 1
                if _tailor_deferrals[key] <= _TAILOR_DEFER_LIMIT:
                    # Bad LLM output, not a bad job: settle nothing, leave it queued, keep the cycle going.
                    summary.failed -= 1
                    summary.tailor_deferred += 1
                    log.warning("submit_tailor_output_deferred", user_id=user_id, job_id=str(job.id),
                                error=type(exc).__name__, attempt=_tailor_deferrals[key])
                    deferral_streak += 1
                    if deferral_streak >= _TAILOR_DEFER_STREAK_LIMIT:
                        # Five bad outputs in a row is a systemic problem (schema/model), not five bad jobs.
                        log.warning("tailor_deferral_streak_break", user_id=user_id, streak=deferral_streak)
                        break
                    continue
                _tailor_deferrals.pop(key, None)
            deferral_streak = 0
            if not prepare_only:  # record it, or the next cycle tailors the same job again
                await _persist_skip(user_id=user_id, job=job, tier=SubmitTier.SKIP, status=SubmitStatus.FAILED,
                                    skip_reason=f"tailor_failed:{type(exc).__name__}")
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Tailor failed for {job.company}: {exc}",
                payload={"job_id": str(job.id), "error": str(exc)},
            )
            continue

        # Critic submit-gate
        verdict = artifact.critic_verdict
        if verdict.verdict != "pass" or not verdict.score >= SUBMIT_GATE_SCORE:
            summary.skipped_critic += 1
            await rate_limiter.release(reservation)
            status = (
                SubmitStatus.BLOCKED_BY_CRITIC
                if verdict.verdict == "block"
                else SubmitStatus.BLOCKED_BY_CRITIC
            )
            skip_reason = (
                "critic_block"
                if verdict.verdict == "block"
                else (
                    "critic_revise"
                    if verdict.verdict == "revise"
                    else "critic_score_below_submit_gate"
                )
            )
            await _persist_skip(
                user_id=user_id,
                job=job,
                tier=SubmitTier.SKIP,
                status=status,
                skip_reason=skip_reason,
                tailored_artifact_id=str(artifact.id),
            )
            await event_bus.emit(
                user_id=user_id,
                kind="submit_blocked_by_critic",
                agent="submitter",
                severity="warn",
                summary=f"Critic {verdict.verdict} ({verdict.score:.2f}) on {job.company}",
                payload={
                    "job_id": str(job.id),
                    "verdict": verdict.verdict,
                    "score": verdict.score,
                },
            )
            continue

        # Review gate: until this platform has earned trust, park the packet
        if prepare_only or await platform_phase(user_id, submit_platform) != TRUSTED_AUTO:
            await rate_limiter.release(reservation)
            if prepare_only:
                if guard: await guard()
                current_job = await Job.get(job.id)
                if (artifact.user_id != user_id or artifact.job_id != str(job.id)
                    or current_job is None or current_job.user_id != user_id
                    or current_job.status != "shortlisted"
                    or (current_job.source, current_job.url, current_job.title, current_job.company, current_job.description)
                       != (job.source, job.url, job.title, job.company, job.description)):
                    summary.failed += 1
                    await event_bus.emit(user_id=user_id, kind="submit_failed", agent="submitter",
                        severity="warn", summary="Selected job or packet changed during preparation",
                        payload={"job_id": str(job.id), "error": "packet_context_changed"})
                    continue
                if guard:
                    history = await Application.find({"user_id": user_id, "job_id": str(job.id)}).to_list()
                    if _history_blocks(history):
                        summary.skipped_in_review += 1
                        continue
                try:
                    await ensure_resume_pdf(artifact)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    summary.failed += 1
                    await event_bus.emit(user_id=user_id, kind="submit_failed", agent="submitter",
                        severity="warn", summary=f"Packet PDF failed for {job.company}",
                        payload={"job_id": str(job.id), "error": type(exc).__name__})
                    continue
            if guard: await guard()
            review = await record_packet(
                user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, status="pending",
            )
            summary.queued_for_review += 1
            await event_bus.emit(
                user_id=user_id,
                kind="submit_review_queued",
                agent="submitter",
                summary=f"Resume packet for {job.company} ({submit_platform}) waiting for your review",
                payload={"job_id": str(job.id), "platform": submit_platform, "review_id": str(review.id)},
            )
            continue

        # Human-flag gate: a pass the critic flagged for a person is never auto-submitted
        flag_reason = _human_flag_reason(verdict)
        if flag_reason:
            summary.skipped_level += 1
            await rate_limiter.release(reservation)
            await _persist_skip(
                user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=flag_reason,
                tailored_artifact_id=str(artifact.id),
            )
            await event_bus.emit(
                user_id=user_id, kind="submit_level_mismatch", agent="submitter", severity="warn",
                summary=f"Needs your decision: {job.title} @ {job.company} ({flag_reason})",
                payload={"job_id": str(job.id), "reason": flag_reason},
            )
            continue

        # Live submit
        try:
            result = await _execute_packet(user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, submitter_cls=submitter_cls, submit_url=submit_url)
            if result is None:
                await rate_limiter.release(reservation)
                summary.skipped_in_review += 1
                continue
        except asyncio.CancelledError:
            await rate_limiter.release(reservation)
            raise
        except Exception as exc:  # noqa: BLE001
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit error on {submit_platform}: {exc}",
                payload={"job_id": str(job.id), "platform": submit_platform, "error": str(exc)},
            )
            continue

        if result.status in (SubmitStatus.SUBMITTED, SubmitStatus.READY_FOR_SUBMIT):
            # Audit trail for packets that went out without a human look
            await record_packet(
                user_id=user_id, job=job, artifact=artifact,
                platform=submit_platform, status="auto",
            )

        if result.status == SubmitStatus.SUBMITTED:
            summary.submitted += 1
            job.status = "applied"
            await Job.get_motor_collection().update_one({"_id": job.id, "user_id": user_id}, {"$set": {"status": "applied"}})
            await event_bus.emit(
                user_id=user_id,
                kind="submit_success",
                agent="submitter",
                summary=f"Applied to {job.company} via {platform}",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "confirmation_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.READY_FOR_SUBMIT:
            if result.error == "handoff_timeout":
                await rate_limiter.release(reservation)
            summary.prepared += 1
            # Job stays in 'shortlisted'; user marks 'applied' via UI after they
            # actually click submit in the visible browser
            await event_bus.emit(
                user_id=user_id,
                kind="submit_ready",
                agent="submitter",
                summary=(f"Form prepared for {job.company}; handoff expired without confirmation"
                         if result.error == "handoff_timeout" else
                         f"Form prepared for {job.company} via {platform}; no submission confirmed"),
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "form_url": result.confirmation_url,
                },
            )
        elif result.status == SubmitStatus.CAPTCHA:
            summary.captcha_paused.add(submit_platform)
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_captcha",
                agent="submitter",
                severity="warn",
                summary=f"Captcha on {submit_platform}: pausing this platform for run",
                payload={"job_id": str(job.id), "platform": submit_platform},
            )
        else:
            summary.failed += 1
            await rate_limiter.release(reservation)
            await event_bus.emit(
                user_id=user_id,
                kind="submit_failed",
                agent="submitter",
                severity="warn",
                summary=f"Submit failed on {submit_platform}: {result.error}",
                payload={
                    "job_id": str(job.id),
                    "platform": submit_platform,
                    "error": result.error,
                },
            )

        # Humanlike pause between submits
        await human_delay()

    log.info("submit_run_complete", **summary.to_dict())
    return summary


async def _persist_skip(
    *,
    user_id: str,
    job: Job,
    tier: SubmitTier,
    status: SubmitStatus,
    skip_reason: str,
    tailored_artifact_id: str | None = None,
    review_id: str | None = None,
    retry_of: str | None = None,
) -> Application:
    doc = Application(
        user_id=user_id,
        job_id=str(job.id),
        tailored_artifact_id=tailored_artifact_id,
        review_id=review_id, retry_of=retry_of, submission_certainty="not_submitted",
        tier=tier.value,
        status=status.value,
        # cache-only: the caller already probed (and a settled verdict is cached); a skip row never re-probes the network
        platform=resolve_submit_platform(job.source, await preresolve_submit_url(job, cached_only=True)) or (job.source or "").lower(),
        skip_reason=skip_reason,
    )
    await doc.insert()
    return doc


def _history_blocks(history, retry_of: str | None = None) -> bool:
    """All history matters: a newer safe skip cannot hide an uncertain attempt."""
    return any(
        row.active_claim or row.submission_certainty != "not_submitted"
        or (row.retry_started and not row.retry_child_id
            and not any(getattr(child, "retry_of", None) == str(row.id) for child in history)
            and str(row.id) != retry_of)
        for row in history
    )


async def _persist_result(*, claim: Application, result) -> Application:
    certainty = "submitted" if result.status == SubmitStatus.SUBMITTED else "unknown"
    updates = {
        "status": result.status.value, "error": result.error,
        "screening_answers": result.screening_answers or None,
        "confirmation_url": result.confirmation_url,
        "confirmation_screenshot_path": result.confirmation_screenshot_path,
        "submission_certainty": certainty, "active_claim": True,
    }
    from datetime import datetime, timezone
    if certainty == "submitted": updates["submitted_at"] = datetime.now(timezone.utc)
    result_update = await Application.get_motor_collection().update_one(
        {"_id": claim.id, "attempt_token": claim.attempt_token, "active_claim": True},
        {"$set": updates},
    )
    if result_update.modified_count != 1:
        raise RuntimeError("Attempt claim no longer owned")
    for key, value in updates.items(): setattr(claim, key, value)
    return claim


async def _execute_packet(*, user_id: str, job, artifact, platform: str, submitter_cls,
                          review_id: str | None = None, retry_of: str | None = None,
                          submit_url: str | None = None) -> Application | None:
    """One durable admission shared by daily, approval and explicit retry paths.

    `submit_url` is the pre-resolved hosted-ATS URL (preresolve_submit_url): the submitter gets a copy of
    the job carrying it, while the stored job (and the identity check above) keep the original URL."""
    current_job = await Job.get(job.id)
    if (current_job is None or current_job.user_id != user_id or current_job.status != "shortlisted"
            or any(getattr(current_job, field, None) != getattr(job, field, None)
                   for field in ("source", "url", "title", "company"))):
        return None
    history = await Application.find({"user_id": user_id, "job_id": str(job.id)}).to_list()
    if _history_blocks(history, retry_of): return None
    claim = Application(user_id=user_id, job_id=str(job.id), tailored_artifact_id=str(artifact.id),
        review_id=review_id, retry_of=retry_of, attempt_token=uuid4().hex, active_claim=True,
        submission_certainty="unknown", tier=(SubmitTier.T2_FORM.value if platform in ('greenhouse', 'lever', 'ashby', 'workday') else SubmitTier.T1_AUTO.value),
        status=SubmitStatus.PENDING.value, platform=platform)
    try:
        await claim.insert()
    except DuplicateKeyError:
        return None
    entered = False
    async def mark_failure(error: str):
        updates = {"status": SubmitStatus.FAILED.value, "error": error,
                   "submission_certainty": "unknown" if entered else "not_submitted",
                   "active_claim": entered}
        written = await Application.get_motor_collection().update_one(
            {"_id": claim.id, "attempt_token": claim.attempt_token, "status": "pending"},
            {"$set": updates})
        if written.modified_count != 1:
            authoritative = await Application.get(claim.id)
            if authoritative is None:
                raise RuntimeError("Attempt claim missing")
            for key in (*updates, "submitted_at"):
                setattr(claim, key, getattr(authoritative, key))
            return
        for key, value in updates.items(): setattr(claim, key, value)
    try:
        await ensure_resume_pdf(artifact)
        async with PlaywrightSession(user_id, platform) as page:
            entered = True
            submit_job = job.model_copy(update={"url": submit_url}) if submit_url and submit_url != job.url else job
            result = await submitter_cls().submit(user_id=user_id, job=submit_job, artifact=artifact, page=page)
        return await _persist_result(claim=claim, result=result)
    except asyncio.CancelledError:
        # Claim remains held even if the bounded cleanup cannot reach Mongo.
        try:
            await asyncio.shield(asyncio.wait_for(mark_failure("Attempt cancelled"), timeout=3))
        except Exception:
            pass
        raise
    except Exception as exc:
        if type(exc).__name__ in _PROVIDER_LIMIT_ERRORS:
            # An LLM quota or bridge timeout while filling the form (screening answers) comes before
            # Submit is pressed, so nothing was sent: drop the claim and leave the job queued.
            await Application.get_motor_collection().delete_one(
                {"_id": claim.id, "attempt_token": claim.attempt_token, "status": "pending"})
            log.warning("submit_paused_provider_limit", job_id=str(job.id), error=type(exc).__name__)
            return None
        await mark_failure(f"Attempt failed ({type(exc).__name__})")
        return claim


async def attempt_single(
    *,
    user_id: str,
    job_id: str,
    artifact_id: str | None = None,
    review_id: str | None = None,
    retry_of: str | None = None,
) -> Application | None:
    """Single-job submit hook for the `tailor → critic → submit` chain from
    apply/orchestrator.py (when `submit_after_pass=True`), and for packets the
    user approved in the review queue (`review_id`).

    Returns the persisted Application or None if rejected pre-submit.
    """
    from beanie import PydanticObjectId

    job = await Job.get(PydanticObjectId(job_id))
    if job is None or job.user_id != user_id:
        return None

    submit_url, settled = await preresolve_submit_url_checked(job)
    platform = resolve_submit_platform(job.source, submit_url)
    if platform in disabled_platforms():
        # Switched off, not unsupported: settle nothing, so turning the platform back on can take the job.
        log.info("submit_platform_disabled", job_id=str(job.id), platform=platform)
        return None
    submitter_cls = SUBMITTER_REGISTRY.get(platform)
    if submitter_cls is None and not settled:
        # A network blip is not a verdict: settle nothing, the job stays shortlisted for a later run.
        log.warning("submit_url_unverified_not_settled", job_id=str(job.id))
        return None
    if submitter_cls is None:
        return await _persist_skip(
            user_id=user_id,
            job=job,
            tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED,
            skip_reason="no_submitter",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    submit_platform = getattr(submitter_cls, "platform_name", platform)

    # Walk the same gates as the daily loop
    killed, _ = await is_killed(user_id)
    if killed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.KILL_SWITCHED, skip_reason="kill_switch",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    ok, _ = is_active(submit_platform)
    if not ok:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.OUTSIDE_HOURS, skip_reason="outside_active_hours",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    if await is_blacklisted(user_id, job.company):
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.BLACKLISTED, skip_reason="blacklisted_pending_t3",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Already applied outside HUNT (outreach ledger): no approval or retry exempts it.
    if _in_outreach_ledger(job):
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.DUPLICATE, skip_reason="already_applied_ledger",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Level gate: above-level roles stop here for a person to decide (before any reservation or
    # tailoring). A packet a person already approved in the review queue (review_id) is exempt.
    if review_id is None:
        level_reason = level_mismatch_reason(job, _persona_years(user_id))
        if level_reason:
            existing = await Application.find_one(
                Application.user_id == user_id,
                Application.job_id == str(job.id),
                Application.status == SubmitStatus.NEEDS_HUMAN_REVIEW.value,
            )
            if existing is not None:
                return existing   # already waiting on a person: never write a second row
            return await _persist_skip(
                user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
                status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=level_reason,
                tailored_artifact_id=artifact_id, retry_of=retry_of,
            )

    reservation = await rate_limiter.check_and_reserve(user_id, submit_platform)
    if not reservation.allowed:
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.RATE_LIMITED, skip_reason=reservation.reason,
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Resolve and validate the exact packet before review or browser work.
    try:
        if artifact_id is None:
            artifact = await tailor_with_critic(user_id=user_id, job_id=str(job.id))
            artifact_id = str(artifact.id)
        else:
            from hunt.apply.models import TailoredArtifact
            artifact = await TailoredArtifact.get(PydanticObjectId(artifact_id))
    except Exception:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="artifact_resolution_failed",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    if artifact is None or artifact.user_id != user_id or artifact.job_id != str(job.id):
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="artifact_identity_mismatch",
        )
    verdict = artifact.critic_verdict
    if verdict.verdict != "pass" or not verdict.score >= SUBMIT_GATE_SCORE:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.BLOCKED_BY_CRITIC, skip_reason="critic_submit_gate",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Review gate. A named review must be the user's approval of this exact job;
    # without one, only a trusted platform may proceed.
    try:
        if review_id is not None:
            review = await get_owned(user_id, review_id)
            cleared = (
                review is not None and review.status == "approved"
                and review.job_id == str(job.id) and review.artifact_id == str(artifact.id)
                and review.platform == submit_platform
            )
        else:
            cleared = await platform_phase(user_id, submit_platform) == TRUSTED_AUTO
            if not cleared and not await already_reviewed(user_id, str(job.id)):
                await record_packet(
                    user_id=user_id, job=job, artifact=artifact,
                    platform=submit_platform, status="pending",
                )
    except Exception:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.FAILED, skip_reason="review_resolution_failed",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )
    if not cleared:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.SKIP,
            status=SubmitStatus.AWAITING_REVIEW, skip_reason="awaiting_review",
            tailored_artifact_id=artifact_id,
            review_id=review_id, retry_of=retry_of,
        )

    # Human-flag gate: a pass flagged for a person is never auto-submitted. A packet a person
    # already approved in the review queue (review_id) is exempt, like the level gate.
    flag_reason = None if review_id is not None else _human_flag_reason(verdict)
    if flag_reason:
        await rate_limiter.release(reservation)
        return await _persist_skip(
            user_id=user_id, job=job, tier=SubmitTier.HUMAN_REVIEW,
            status=SubmitStatus.NEEDS_HUMAN_REVIEW, skip_reason=flag_reason,
            tailored_artifact_id=artifact_id, retry_of=retry_of,
        )

    try:
        result = await _execute_packet(user_id=user_id, job=job, artifact=artifact,
            platform=submit_platform, submitter_cls=submitter_cls, review_id=review_id, retry_of=retry_of,
            submit_url=submit_url)
    except asyncio.CancelledError:
        await rate_limiter.release(reservation)
        raise
    except Exception:
        await rate_limiter.release(reservation)
        raise
    if result is None:
        await rate_limiter.release(reservation)
        return None
    if result.status not in (SubmitStatus.SUBMITTED, SubmitStatus.READY_FOR_SUBMIT) or result.error == "handoff_timeout":
        await rate_limiter.release(reservation)
    if result.status == SubmitStatus.SUBMITTED:
        job.status = "applied"
        await Job.get_motor_collection().update_one({"_id": job.id, "user_id": user_id}, {"$set": {"status": "applied"}})
    return result


async def _requeue_cli(user_id: str, since_iso: str) -> int:
    from hunt.db import close_db, init_db

    await init_db([Application])
    try:
        return await requeue_blocked_by_critic(user_id, datetime.fromisoformat(since_iso))
    finally:
        await close_db()


if __name__ == "__main__":
    # Operator entry (not run by the worker):
    #   python -m hunt.submit.orchestrator requeue-blocked-by-critic <user_id> <since ISO-8601>
    import sys

    if len(sys.argv) != 4 or sys.argv[1] != "requeue-blocked-by-critic":
        raise SystemExit("usage: python -m hunt.submit.orchestrator requeue-blocked-by-critic <user_id> <since ISO-8601>")
    print(asyncio.run(_requeue_cli(sys.argv[2], sys.argv[3])))
