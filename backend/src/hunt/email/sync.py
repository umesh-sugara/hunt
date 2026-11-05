from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from hunt.email.classifier import classify
from hunt.email.gmail_client import fetch_recent
from hunt.email.models import EmailAccount, EmailMessage, Interview
from hunt.email.oauth import credentials_from_record
from hunt.email.reconciler import match_job_for_email
from hunt.jobs.models import Job
from hunt.logging import log


_STATUS_BY_CLASS = {
    "rejection": "rejected",
    "offer": "offer",
    "interview_invite": "interview",
}


async def sync_user_email(*, user_id: str, max_results: int = 50, guard=None) -> dict:
    if guard: await guard()
    account = await EmailAccount.find_one(EmailAccount.user_id == user_id)
    if account is None:
        return {"synced": 0, "reason": "no account connected"}

    creds = credentials_from_record(
        access_token=account.access_token,
        refresh_token=account.refresh_token,
        expiry=account.token_expiry,
    )
    # Token may have refreshed inline; persist new value if changed
    if creds.token != account.access_token:
        account.access_token = creds.token
        account.token_expiry = (creds.expiry or account.token_expiry).replace(tzinfo=timezone.utc) \
            if creds.expiry and creds.expiry.tzinfo is None else (creds.expiry or account.token_expiry)
        if guard: await guard()
        await account.save()

    fetched = await asyncio.to_thread(fetch_recent, creds, max_results=max_results)
    if guard: await guard()

    eligible_statuses = ["applied", "interview", "offer", "rejected", "ghosted"]
    candidate_jobs = await Job.find({"user_id": user_id, "status": {"$in": eligible_statuses}}).to_list()
    job_dicts = [{"id": str(j.id), "company": j.company, "external_id": j.external_id, "url": j.url} for j in candidate_jobs]

    new_count = 0
    invites = 0
    for mail in fetched:
        if guard: await guard()
        existing = await EmailMessage.find_one(
            EmailMessage.user_id == user_id,
            EmailMessage.provider_message_id == mail.provider_message_id,
        )
        if existing:
            continue

        cls = await asyncio.to_thread(
            classify,
            subject=mail.subject,
            from_addr=mail.from_addr,
            body_text=mail.body_text,
        )
        if guard: await guard()
        matched_job_id = match_job_for_email(
            from_addr=mail.from_addr, subject=mail.subject, body=mail.body_text,
            candidate_jobs=job_dicts, classification=cls,
        )

        msg_doc = EmailMessage(
            user_id=user_id,
            provider_message_id=mail.provider_message_id,
            thread_id=mail.thread_id,
            from_addr=mail.from_addr,
            subject=mail.subject,
            snippet=mail.snippet,
            body_text=mail.body_text[:10000],
            received_at=mail.received_at,
            classification=cls.classification,
            classification_confidence=cls.confidence,
            matched_job_id=matched_job_id,
        )
        if guard: await guard()
        await msg_doc.insert()
        new_count += 1

        from hunt.cockpit.bus import event_bus
        await event_bus.emit(
            user_id=user_id, kind="email_classified", agent="email",
            summary=f"{cls.classification}: {mail.subject[:60]}",
            payload={"classification": cls.classification, "from": mail.from_addr, "matched_job_id": matched_job_id},
        )
        if cls.classification == "interview_invite" and cls.interview:
            await event_bus.emit(
                user_id=user_id, kind="interview_detected", agent="email",
                summary=f"Interview: {cls.interview.company} · {cls.interview.scheduled_at or 'TBD'}",
                payload={"company": cls.interview.company, "scheduled_at": str(cls.interview.scheduled_at)},
            )

        # Update Job status if matched
        if matched_job_id and cls.classification in _STATUS_BY_CLASS:
            job = next((j for j in candidate_jobs if str(j.id) == matched_job_id), None)
            if job is not None:
                if guard: await guard()
                updated = await Job.get_motor_collection().update_one(
                    {"_id": job.id, "user_id": user_id, "status": job.status},
                    {"$set": {"status": _STATUS_BY_CLASS[cls.classification]}},
                )
                if updated.modified_count:
                    job.status = _STATUS_BY_CLASS[cls.classification]

        # Create Interview if invite
        if cls.classification == "interview_invite" and cls.interview:
            iv = Interview(
                user_id=user_id,
                job_id=matched_job_id,
                company=cls.interview.company,
                role=cls.interview.role,
                scheduled_at=cls.interview.scheduled_at,
                format=cls.interview.format,
                link=cls.interview.link,
                raw_email_id=str(msg_doc.id),
            )
            if guard: await guard()
            await iv.insert()
            invites += 1

    account.last_synced_at = datetime.now(timezone.utc)
    if guard: await guard()
    await account.save()

    log.info("email_sync_complete", user_id=user_id, fetched=len(fetched), new=new_count, invites=invites)
    return {"fetched": len(fetched), "new": new_count, "invites": invites}
