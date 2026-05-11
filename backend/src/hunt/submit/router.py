from __future__ import annotations

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.submit.models import (
    Application,
    ApplicationOut,
    CompanyBlacklist,
    CompanyBlacklistOut,
    KillSwitchFlag,
    KillSwitchOut,
    RateLimitOut,
)
from hunt.submit.orchestrator import run_daily_submits
from hunt.submit.safety import rate_limiter
from hunt.submit.safety.blacklist import normalize
from hunt.submit.safety.kill_switch import set_user_kill

router = APIRouter()


class RunRequest(BaseModel):
    target_total_today: int = Field(100, ge=1, le=200)


class KillSwitchRequest(BaseModel):
    enabled: bool
    reason: str = ""


class BlacklistAddRequest(BaseModel):
    company_name: str
    reason: str = "user blacklist"


def _app_to_out(doc: Application) -> ApplicationOut:
    return ApplicationOut(
        id=str(doc.id),
        job_id=doc.job_id,
        tier=doc.tier,
        status=doc.status,
        platform=doc.platform,
        skip_reason=doc.skip_reason,
        attempted_at=doc.attempted_at,
        submitted_at=doc.submitted_at,
        error=doc.error,
        confirmation_url=doc.confirmation_url,
        confirmation_screenshot_path=doc.confirmation_screenshot_path,
    )


def _bl_to_out(doc: CompanyBlacklist) -> CompanyBlacklistOut:
    return CompanyBlacklistOut(
        id=str(doc.id),
        user_id=doc.user_id,
        company_name_display=doc.company_name_display,
        reason=doc.reason,
        added_at=doc.added_at,
        is_global=(doc.user_id is None),
    )


@router.post("/run")
async def trigger_run(
    req: RunRequest, user: User = Depends(get_current_user)
) -> dict:
    summary = await run_daily_submits(
        user_id=str(user.id), target_total_today=req.target_total_today
    )
    return summary.to_dict()


@router.get("/applications", response_model=list[ApplicationOut])
async def list_applications(
    user: User = Depends(get_current_user),
    limit: int = Query(100, ge=1, le=500),
    status_filter: str | None = Query(None, alias="status"),
) -> list[ApplicationOut]:
    q = Application.find(Application.user_id == str(user.id))
    if status_filter:
        q = q.find(Application.status == status_filter)
    items = await q.sort(-Application.attempted_at).limit(limit).to_list()
    return [_app_to_out(d) for d in items]


@router.get("/rate-limits", response_model=list[RateLimitOut])
async def get_rate_limits(user: User = Depends(get_current_user)) -> list[RateLimitOut]:
    rows = await rate_limiter.current_state(str(user.id))
    return [RateLimitOut(**r) for r in rows]


@router.get("/kill-switch", response_model=KillSwitchOut)
async def get_kill_switch(user: User = Depends(get_current_user)) -> KillSwitchOut:
    flag = await KillSwitchFlag.find_one(KillSwitchFlag.user_id == str(user.id))
    if flag is None:
        return KillSwitchOut(enabled=False, reason="", set_at=None)
    return KillSwitchOut(enabled=flag.enabled, reason=flag.reason, set_at=flag.set_at)


@router.post("/kill-switch", response_model=KillSwitchOut)
async def set_kill_switch(
    req: KillSwitchRequest, user: User = Depends(get_current_user)
) -> KillSwitchOut:
    flag = await set_user_kill(str(user.id), req.enabled, req.reason)
    return KillSwitchOut(enabled=flag.enabled, reason=flag.reason, set_at=flag.set_at)


@router.get("/blacklist", response_model=list[CompanyBlacklistOut])
async def list_blacklist(
    user: User = Depends(get_current_user),
) -> list[CompanyBlacklistOut]:
    items = await CompanyBlacklist.find(
        {"$or": [{"user_id": None}, {"user_id": str(user.id)}]}
    ).to_list()
    return [_bl_to_out(d) for d in items]


@router.post(
    "/blacklist",
    response_model=CompanyBlacklistOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_blacklist(
    req: BlacklistAddRequest, user: User = Depends(get_current_user)
) -> CompanyBlacklistOut:
    norm = normalize(req.company_name)
    if not norm:
        raise HTTPException(400, "company_name must be non-empty")

    existing = await CompanyBlacklist.find_one(
        CompanyBlacklist.user_id == str(user.id),
        CompanyBlacklist.company_name_normalized == norm,
    )
    if existing is not None:
        return _bl_to_out(existing)

    doc = CompanyBlacklist(
        user_id=str(user.id),
        company_name_normalized=norm,
        company_name_display=req.company_name,
        reason=req.reason,
    )
    await doc.insert()
    return _bl_to_out(doc)


@router.delete(
    "/blacklist/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_blacklist(
    entry_id: str, user: User = Depends(get_current_user)
):
    doc = await CompanyBlacklist.get(PydanticObjectId(entry_id))
    if doc is None:
        raise HTTPException(404, "entry not found")
    if doc.user_id is None:
        raise HTTPException(403, "cannot delete global seed entries")
    if doc.user_id != str(user.id):
        raise HTTPException(403, "not your entry")
    await doc.delete()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
