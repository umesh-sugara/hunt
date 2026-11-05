"""Public ATS job boards: Greenhouse, Lever, Ashby.

Each company publishes every opening through an unauthenticated JSON API, so no login or
cookies are needed. The source keeps technical roles only (engineering, data, ML, research,
solutions); location, salary, title and level are not filtered here, they only rank the job
later (hunt.jobs.orchestrator._rank_score). One dead or renamed board never stops the rest.

Slugs were probed live on 2026-11-06 (138 boards, ~16k open jobs). Add a company by adding
its board slug to the matching tuple.
"""
from __future__ import annotations

import asyncio
import html
import re
from datetime import datetime, timezone

import httpx

from hunt.jobs.models import RawJob
from hunt.jobs.sources.base import JobSource
from hunt.logging import log

GREENHOUSE_SLUGS: tuple[str, ...] = tuple("""
airbnb airtable anthropic asana assemblyai bitwarden blockchain brex cloudflare cockroachlabs coinbase
comet consensys coreweave coursera cresta databricks datadog descript discord dremio dropbox druva
duolingo elastic figma fivetran flexport gemini gitlab grafanalabs groww gusto honeycomb instacart
intercom labelbox mercury mixpanel mongodb motive netskope nuro observeai okta otter pinterest
planetscale ramp reddit remote robinhood rubrik salesloft samsara scaleai sigmoid singlestore smartsheet
snorkelai stabilityai starburst stripe suki tailscale togetherai twilio typeface udemy vercel verkada
waymo wrike zscaler
""".split())

LEVER_SLUGS: tuple[str, ...] = tuple("cred hevodata meesho mindtickle neon".split())

ASHBY_SLUGS: tuple[str, ...] = tuple("""
1password abridge airbyte alchemy ambiencehealthcare amplitude anyscale astronomer atlan baseten
benchling cerebras clerk clickhouse clickup cohere consensys crusoe decagon deepgram doppler dust
elevenlabs gamma harvey hightouch insitro lambda langchain linear llamaindex midjourney miro modal
nabla neon notion openai orca perplexity pinecone plaid posthog prefect ramp redis replit sarvam
sentry shieldai sierra skydio snowflake snyk supabase synthesia temporal weaviate webflow workos
writer zapier
""".split())

_TECH = re.compile(
    r"engineer|developer|scientist|research|\bml\b|\bai\b|machine learning|data|architect|devops|\bsre\b|"
    r"reliability|platform|infrastructure|backend|full[- ]?stack|software|solutions|deployed|technical|llm|nlp",
    re.I,
)
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"[ \t\r\f\v]+")


def _text(raw_html: str | None) -> str:
    """Greenhouse sends entity-escaped HTML; return plain text."""
    s = _TAG.sub(" ", html.unescape(html.unescape(raw_html or "")))
    return _SPACE.sub(" ", s).strip()


def _when(value) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None


def _company(slug: str) -> str:
    return slug.replace("-", " ").title()


class _BoardSource(JobSource):
    slugs: tuple[str, ...] = ()

    def __init__(self, *, slugs=None, transport: httpx.AsyncBaseTransport | None = None,
                 concurrency: int = 8) -> None:
        if slugs is not None:
            self.slugs = tuple(slugs)
        self._transport = transport
        self._concurrency = concurrency

    def _url(self, slug: str) -> str:
        raise NotImplementedError

    def _parse(self, slug: str, payload) -> list[RawJob]:
        raise NotImplementedError

    async def fetch(self, *, query: str | None = None, limit: int = 50_000) -> list[RawJob]:
        sem = asyncio.Semaphore(self._concurrency)

        async def one(client: httpx.AsyncClient, slug: str) -> list[RawJob]:
            async with sem:
                try:
                    r = await client.get(self._url(slug))
                    r.raise_for_status()
                    return [j for j in self._parse(slug, r.json()) if _TECH.search(j.title)]
                except Exception as exc:  # one board failing must not stop the others
                    log.warning("ats_board_fetch_failed", source=self.name, slug=slug, error=type(exc).__name__)
                    return []

        async with httpx.AsyncClient(transport=self._transport, timeout=30.0,
                                     headers={"User-Agent": "hunt/1.0"}) as client:
            batches = await asyncio.gather(*(one(client, s) for s in self.slugs))
        jobs = [j for batch in batches for j in batch]
        jobs.sort(key=lambda j: j.posted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        log.info("ats_board_fetched", source=self.name, boards=len(self.slugs), count=len(jobs))
        return jobs[: max(0, limit)]


class GreenhouseBoardSource(_BoardSource):
    name = "greenhouse"
    slugs = GREENHOUSE_SLUGS

    def _url(self, slug: str) -> str:
        return f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"

    def _parse(self, slug: str, payload) -> list[RawJob]:
        out = []
        for j in payload.get("jobs", []):
            location = (j.get("location") or {}).get("name")
            out.append(RawJob(
                source=self.name, external_id=f"{slug}:{j['id']}", title=j.get("title", ""),
                company=j.get("company_name") or _company(slug),
                # Canonical hosted form: the company's own careers URL would fail the submitter's host check.
                url=f"https://job-boards.greenhouse.io/{slug}/jobs/{j['id']}",
                description=_text(j.get("content")), location=location,
                remote=bool(location and "remote" in location.lower()),
                posted_at=_when(j.get("first_published") or j.get("updated_at")),
                raw={"board": slug, "id": j["id"], "absolute_url": j.get("absolute_url")},
            ))
        return out


class LeverBoardSource(_BoardSource):
    name = "lever"
    slugs = LEVER_SLUGS

    def _url(self, slug: str) -> str:
        return f"https://api.lever.co/v0/postings/{slug}?mode=json"

    def _parse(self, slug: str, payload) -> list[RawJob]:
        out = []
        for j in payload if isinstance(payload, list) else []:
            location = (j.get("categories") or {}).get("location")
            salary = j.get("salaryRange") or {}
            out.append(RawJob(
                source=self.name, external_id=f"{slug}:{j['id']}", title=j.get("text", ""),
                company=_company(slug), url=j.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{j['id']}",
                description=j.get("descriptionPlain") or _text(j.get("description")), location=location,
                remote=j.get("workplaceType") == "remote" or bool(location and "remote" in location.lower()),
                posted_at=_when(j.get("createdAt")),
                salary_min=salary.get("min"), salary_max=salary.get("max"),
                raw={"board": slug, "id": j["id"], "currency": salary.get("currency")},
            ))
        return out


class AshbyBoardSource(_BoardSource):
    name = "ashby"
    slugs = ASHBY_SLUGS

    def _url(self, slug: str) -> str:
        return f"https://api.ashbyhq.com/posting-api/job-board/{slug}"

    def _parse(self, slug: str, payload) -> list[RawJob]:
        out = []
        for j in payload.get("jobs", []):
            if j.get("isListed") is False:
                continue
            location = j.get("location")
            out.append(RawJob(
                source=self.name, external_id=f"{slug}:{j['id']}", title=j.get("title", ""),
                company=_company(slug), url=j.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{j['id']}",
                description=j.get("descriptionPlain") or _text(j.get("descriptionHtml")), location=location,
                remote=bool(j.get("isRemote")) or j.get("workplaceType") == "Remote",
                posted_at=_when(j.get("publishedAt")),
                raw={"board": slug, "id": j["id"]},
            ))
        return out
