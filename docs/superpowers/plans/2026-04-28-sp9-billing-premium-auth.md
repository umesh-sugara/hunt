# SP-9 — Billing + Premium Auth Implementation Plan

> Use superpowers:subagent-driven-development. Steps use `- [ ]` checkboxes.

**Goal:** Add Stripe subscription billing + Google OAuth social sign-in. After this sub-project, free-tier users can do everything except trigger `/jobs/hunt` (gated behind a paywall); paying users hit the same endpoint without restriction. Sign-in supports email/password OR "Continue with Google."

**Architecture:**
- Stripe Checkout for subscription → webhook updates `User.subscription_status`
- Paywall enforced via a FastAPI dependency `require_active_subscription` on hunt + tailor endpoints
- Google OAuth (Authlib) on the auth router — issues the same `hunt_session` cookie our existing flow uses
- MFA / GitHub login are explicitly **deferred** (one polish PR each later)

---

## Pre-requisite: One-time Stripe + Google setup

Before live billing works, the user creates:

**Stripe (test mode):**
1. https://dashboard.stripe.com → API keys → copy **Secret key** (`sk_test_...`)
2. Products → Create product "HUNT Pro" → Add price ($15/mo recurring) → copy **Price ID** (`price_...`)
3. Webhooks → Add endpoint `http://localhost:8005/billing/stripe/webhook` → events: `checkout.session.completed`, `customer.subscription.deleted`, `invoice.payment_failed` → copy **Signing secret** (`whsec_...`)

**Google OAuth (already partially done in SP-4):**
- Existing OAuth client works. Just add scope `openid email profile` to the consent screen.

**`.env` additions (auto-added to `.env.example`):**
```
STRIPE_SECRET_KEY=""
STRIPE_PRICE_ID=""
STRIPE_WEBHOOK_SECRET=""
STRIPE_SUCCESS_URL="http://localhost:3001/dashboard?upgraded=1"
STRIPE_CANCEL_URL="http://localhost:3001/dashboard?upgrade_cancelled=1"
```

---

## File Structure

**Backend new:**
- `backend/src/hunt/billing/__init__.py`
- `backend/src/hunt/billing/models.py` — adds `subscription_status` etc to a small companion doc (kept on `User` directly is simpler)
- `backend/src/hunt/billing/router.py` — `/billing/checkout`, `/billing/portal`, `/billing/stripe/webhook`
- `backend/src/hunt/billing/dependencies.py` — `require_active_subscription`
- `backend/src/hunt/auth/google_oauth.py` — Google sign-in flow (separate from the gmail-readonly OAuth in `email/oauth.py`)
- `backend/tests/test_billing_router.py`
- `backend/tests/test_paywall_dependency.py`

**Backend modified:**
- `backend/pyproject.toml` — add `stripe>=11`
- `backend/src/hunt/auth/models.py` — add `subscription_status: str = "free"`, `stripe_customer_id`, `stripe_subscription_id` fields to `User`
- `backend/src/hunt/auth/router.py` — add `/auth/google/start` and `/auth/google/callback` routes
- `backend/src/hunt/jobs/router.py` — gate `/jobs/hunt` with `require_active_subscription`
- `backend/src/hunt/apply/router.py` — gate `/apply/{id}/tailor` with `require_active_subscription`
- `backend/src/hunt/main.py` — include billing router

**Frontend new:**
- `frontend/lib/billing.ts`
- `frontend/components/auth/GoogleButton.tsx`

**Frontend modified:**
- `frontend/app/auth/page.tsx` — "Continue with Google" button + handle callback
- `frontend/app/(app)/dashboard/page.tsx` — paywall banner if free tier; "Manage subscription" if pro

---

## Phase A — User schema + Google OAuth login

### Task A1: User subscription fields + bcrypt nullable

**Files:** modify `backend/src/hunt/auth/models.py`

- [ ] Add fields to `User` model (after existing `settings`):
  ```python
      subscription_status: str = "free"  # free | active | past_due | canceled
      stripe_customer_id: str | None = None
      stripe_subscription_id: str | None = None
  ```
- [ ] Make `password_hash` optional (Google sign-in users have no password):
  ```python
      password_hash: str | None = None
  ```
- [ ] In `backend/src/hunt/auth/router.py` `_create_session` and `signup`, add a guard:  if `payload.password` is provided, hash it; for new fields ensure backward compat. Because all existing users have `password_hash` set, no migration needed.

  In `login`:
  ```python
      if user is None or not user.password_hash or not verify_password(payload.password, user.password_hash):
          raise HTTPException(...)
  ```

- [ ] Commit:
```
git add backend/src/hunt/auth/models.py backend/src/hunt/auth/router.py
git commit -m "feat(auth): User subscription fields + nullable password_hash"
```

---

### Task A2: Google OAuth login

**Files:** `backend/src/hunt/auth/google_oauth.py`, modify `backend/src/hunt/auth/router.py`

- [ ] Write `google_oauth.py`:

```python
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from google_auth_oauthlib.flow import Flow

from hunt.config import get_settings


SCOPES_LOGIN = ["openid", "email", "profile"]


def _flow(redirect_uri: str) -> Flow:
    s = get_settings()
    config = {
        "web": {
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }
    flow = Flow.from_client_config(config, scopes=SCOPES_LOGIN)
    flow.redirect_uri = redirect_uri
    return flow


_LOGIN_STATE: dict[str, datetime] = {}


def authorization_url(redirect_uri: str) -> tuple[str, str]:
    flow = _flow(redirect_uri)
    state = secrets.token_urlsafe(24)
    _LOGIN_STATE[state] = datetime.now(timezone.utc)
    url, _ = flow.authorization_url(prompt="select_account", state=state)
    return url, state


def consume_state(state: str) -> bool:
    """Accept the state if it was issued in the last 10 minutes."""
    issued = _LOGIN_STATE.pop(state, None)
    if issued is None:
        return False
    return (datetime.now(timezone.utc) - issued).total_seconds() < 600


def exchange_code(code: str, redirect_uri: str) -> dict:
    flow = _flow(redirect_uri)
    flow.fetch_token(code=code)
    creds = flow.credentials
    # Get user info
    import requests
    r = requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()  # {sub, email, name, picture, ...}
```

- [ ] In `backend/src/hunt/auth/router.py`, add new endpoints + import. Use a different prefix path so they don't clash with email's existing `oauth/callback`:

```python
from hunt.auth.google_oauth import authorization_url as google_auth_url, consume_state, exchange_code as google_exchange


@router.get("/google/start")
async def google_start():
    s = get_settings()
    redirect_uri = s.google_redirect_uri.rsplit("/", 1)[0] + "/google/callback"
    url, _state = google_auth_url(redirect_uri)
    return {"authorize_url": url}


@router.get("/google/callback")
async def google_callback(request: Request, response: Response, code: str, state: str):
    s = get_settings()
    if not consume_state(state):
        raise HTTPException(400, "invalid OAuth state")
    redirect_uri = s.google_redirect_uri.rsplit("/", 1)[0] + "/google/callback"
    profile = google_exchange(code, redirect_uri)
    email = profile.get("email", "").lower()
    if not email:
        raise HTTPException(400, "google did not return an email")

    user = await User.find_one(User.email == email)
    if user is None:
        user = User(email=email, password_hash=None)
        await user.insert()

    user.last_login = datetime.now(timezone.utc)
    await user.save()
    token = await _create_session(user, request)
    _set_session_cookie(response, token, s.auth_session_days)

    # Redirect to frontend dashboard
    from fastapi.responses import RedirectResponse
    rr = RedirectResponse(url="http://localhost:3001/dashboard?google_login=1")
    # Re-attach cookie on the redirect response (FastAPI's `response` mutation does not propagate)
    rr.set_cookie(
        key=COOKIE_NAME, value=token, max_age=s.auth_session_days * 86400,
        httponly=True, secure=s.auth_cookie_secure, samesite="lax", path="/",
    )
    return rr
```

Note: `google_redirect_uri` from settings ends in `/email/oauth/callback`. We swap to `/google/callback` for sign-in. The user must add **both** redirect URIs to their Google OAuth client.

- [ ] Commit:
```
git add backend/src/hunt/auth/google_oauth.py backend/src/hunt/auth/router.py
git commit -m "feat(auth): Google OAuth sign-in (separate from gmail-readonly)"
```

---

## Phase B — Stripe + Paywall

### Task B1: Add Stripe + settings

- [ ] `backend/pyproject.toml` add `"stripe>=11"`
- [ ] `backend/src/hunt/config.py` add:
```python
    stripe_secret_key: str = Field("", alias="STRIPE_SECRET_KEY")
    stripe_price_id: str = Field("", alias="STRIPE_PRICE_ID")
    stripe_webhook_secret: str = Field("", alias="STRIPE_WEBHOOK_SECRET")
    stripe_success_url: str = Field("http://localhost:3001/dashboard?upgraded=1", alias="STRIPE_SUCCESS_URL")
    stripe_cancel_url: str = Field("http://localhost:3001/dashboard?upgrade_cancelled=1", alias="STRIPE_CANCEL_URL")
```
- [ ] `.env.example` — add Stripe section.
- [ ] Rebuild: `docker compose build backend`
- [ ] Commit:
```
git add backend/pyproject.toml backend/src/hunt/config.py .env.example
git commit -m "chore(deps): add stripe + Stripe env vars"
```

---

### Task B2: Paywall dependency + tests

**Files:** `backend/src/hunt/billing/__init__.py`, `billing/dependencies.py`, `tests/test_paywall_dependency.py`

- [ ] Write `__init__.py`: `"""Billing: Stripe subscription + paywall."""`

- [ ] Write `dependencies.py`:

```python
from __future__ import annotations

from fastapi import Depends, HTTPException, status

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User


_ACTIVE = {"active", "trialing"}


async def require_active_subscription(user: User = Depends(get_current_user)) -> User:
    if user.subscription_status not in _ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Active subscription required. Upgrade at /dashboard.",
        )
    return user
```

- [ ] Write test:

```python
import os
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "fake")
os.environ.setdefault("GEMINI_API_KEY", "fake")


@pytest.mark.asyncio
async def test_hunt_blocked_for_free_user(client):
    await client.post("/auth/signup", json={"email": "free@b.co", "password": "hunter2!"})
    r = await client.post("/jobs/hunt", json={"query": "x", "use_remotive": True})
    assert r.status_code == 402
    assert "subscription" in r.json()["detail"].lower()


@pytest.mark.asyncio
async def test_hunt_allowed_for_active_user(client, monkeypatch):
    await client.post("/auth/signup", json={"email": "pro@b.co", "password": "hunter2!"})
    me = (await client.get("/auth/me")).json()
    from hunt.auth.models import User
    from beanie import PydanticObjectId
    user = await User.get(PydanticObjectId(me["id"]))
    user.subscription_status = "active"
    await user.save()

    # Even though source might fail (no live network), we just check paywall doesn't 402
    r = await client.post("/jobs/hunt", json={"query": "x", "use_remotive": False})
    # No source enabled → 400; the key is it's NOT 402
    assert r.status_code != 402
```

- [ ] Commit:
```
git add backend/src/hunt/billing/__init__.py backend/src/hunt/billing/dependencies.py backend/tests/test_paywall_dependency.py
git commit -m "feat(billing): require_active_subscription dependency + tests"
```

---

### Task B3: Gate hunt + tailor with paywall

- [ ] In `backend/src/hunt/jobs/router.py`, change the `trigger_hunt` signature:
```python
from hunt.billing.dependencies import require_active_subscription

@router.post("/hunt", ...)
async def trigger_hunt(req: HuntRequest, user: User = Depends(require_active_subscription)):
    ...
```

- [ ] Same change in `backend/src/hunt/apply/router.py` for `tailor`.

- [ ] Commit:
```
git add backend/src/hunt/jobs/router.py backend/src/hunt/apply/router.py
git commit -m "feat(billing): gate hunt + tailor behind active subscription"
```

---

### Task B4: Stripe checkout + webhook router

**Files:** `backend/src/hunt/billing/router.py`, modify `main.py`

- [ ] Write `billing/router.py`:

```python
from __future__ import annotations

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request, status

from hunt.auth.dependencies import get_current_user
from hunt.auth.models import User
from hunt.config import get_settings
from hunt.logging import log


router = APIRouter()


def _ensure_stripe() -> None:
    s = get_settings()
    if not s.stripe_secret_key:
        raise HTTPException(503, "Stripe not configured")
    stripe.api_key = s.stripe_secret_key


@router.post("/checkout")
async def create_checkout(user: User = Depends(get_current_user)) -> dict:
    _ensure_stripe()
    s = get_settings()
    if not s.stripe_price_id:
        raise HTTPException(503, "STRIPE_PRICE_ID not set")
    session = stripe.checkout.Session.create(
        mode="subscription",
        line_items=[{"price": s.stripe_price_id, "quantity": 1}],
        customer_email=user.email,
        client_reference_id=str(user.id),
        success_url=s.stripe_success_url,
        cancel_url=s.stripe_cancel_url,
    )
    return {"url": session.url}


@router.post("/portal")
async def billing_portal(user: User = Depends(get_current_user)) -> dict:
    _ensure_stripe()
    s = get_settings()
    if not user.stripe_customer_id:
        raise HTTPException(400, "no Stripe customer for this user yet")
    portal = stripe.billing_portal.Session.create(
        customer=user.stripe_customer_id,
        return_url=s.stripe_success_url,
    )
    return {"url": portal.url}


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request) -> dict:
    s = get_settings()
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, s.stripe_webhook_secret)
    except stripe.error.SignatureVerificationError:  # type: ignore[attr-defined]
        raise HTTPException(400, "invalid signature") from None
    except Exception as exc:
        raise HTTPException(400, f"invalid webhook: {exc}") from None

    etype = event["type"]
    data = event["data"]["object"]

    if etype == "checkout.session.completed":
        user_id = data.get("client_reference_id")
        customer_id = data.get("customer")
        sub_id = data.get("subscription")
        if user_id and customer_id and sub_id:
            from beanie import PydanticObjectId
            user = await User.get(PydanticObjectId(user_id))
            if user:
                user.stripe_customer_id = customer_id
                user.stripe_subscription_id = sub_id
                user.subscription_status = "active"
                await user.save()
                log.info("subscription_activated", user_id=user_id)

    elif etype == "customer.subscription.deleted":
        sub_id = data.get("id")
        user = await User.find_one(User.stripe_subscription_id == sub_id)
        if user:
            user.subscription_status = "canceled"
            await user.save()
            log.info("subscription_canceled", user_id=str(user.id))

    elif etype == "invoice.payment_failed":
        sub_id = data.get("subscription")
        user = await User.find_one(User.stripe_subscription_id == sub_id)
        if user:
            user.subscription_status = "past_due"
            await user.save()
            log.info("subscription_past_due", user_id=str(user.id))

    return {"received": True}
```

- [ ] Modify `main.py`:
```python
    from hunt.billing.router import router as billing_router
    app.include_router(billing_router, prefix="/billing", tags=["billing"])
```

- [ ] Commit:
```
git add backend/src/hunt/billing/router.py backend/src/hunt/main.py
git commit -m "feat(billing): Stripe checkout + portal + webhook endpoints"
```

---

### Task B5: Billing API E2E test (mocked Stripe)

**Files:** `backend/tests/test_billing_router.py`

- [ ] Write test:

```python
import os
from unittest.mock import patch, MagicMock

import pytest

os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_fake")
os.environ.setdefault("STRIPE_PRICE_ID", "price_fake")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_fake")


@pytest.mark.asyncio
async def test_checkout_returns_stripe_url(client):
    await client.post("/auth/signup", json={"email": "ck@b.co", "password": "hunter2!"})
    fake_session = MagicMock(url="https://checkout.stripe.com/c/pay/cs_test_123")
    with patch("hunt.billing.router.stripe.checkout.Session.create", return_value=fake_session):
        r = await client.post("/billing/checkout")
    assert r.status_code == 200
    assert "checkout.stripe.com" in r.json()["url"]


@pytest.mark.asyncio
async def test_checkout_requires_auth(client):
    r = await client.post("/billing/checkout")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_portal_400_without_customer(client):
    await client.post("/auth/signup", json={"email": "pp@b.co", "password": "hunter2!"})
    r = await client.post("/billing/portal")
    assert r.status_code == 400
```

- [ ] Run, expect 3 passed.

- [ ] Commit:
```
git add backend/tests/test_billing_router.py
git commit -m "test(billing): checkout + auth + portal-no-customer"
```

---

## Phase C — Frontend

### Task C1: Frontend hooks + Google button + paywall banner

**Files:** `frontend/lib/billing.ts`, `frontend/components/auth/GoogleButton.tsx`, modify `frontend/app/auth/page.tsx`, `frontend/app/(app)/dashboard/page.tsx`

- [ ] Write `frontend/lib/billing.ts`:

```ts
"use client";

import { useMutation } from "@tanstack/react-query";
import { api } from "./api";

export function useCheckout() {
  return useMutation({
    mutationFn: () => api<{ url: string }>("/billing/checkout", { method: "POST" }),
  });
}

export function useBillingPortal() {
  return useMutation({
    mutationFn: () => api<{ url: string }>("/billing/portal", { method: "POST" }),
  });
}
```

- [ ] Write `frontend/components/auth/GoogleButton.tsx`:

```tsx
"use client";

export function GoogleButton() {
  const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8005";
  return (
    <button
      onClick={async () => {
        const res = await fetch(`${API_BASE}/auth/google/start`, { credentials: "include" });
        const { authorize_url } = await res.json();
        window.location.href = authorize_url;
      }}
      className="w-full border border-rule py-3 hover:border-ink transition text-sm"
    >
      Continue with Google
    </button>
  );
}
```

- [ ] In `frontend/app/auth/page.tsx`, add `<GoogleButton />` below the form:

```tsx
import { GoogleButton } from "../../components/auth/GoogleButton";
// ...
        <button type="submit" ...>Continue</button>
        <div className="my-4 text-xs uppercase tracking-wider text-muted text-center">or</div>
        <GoogleButton />
```

- [ ] In `frontend/app/(app)/dashboard/page.tsx`, add a paywall banner near the top (below `<header>`):

```tsx
import { useCheckout, useBillingPortal } from "../../../lib/billing";

// inside component:
const checkout = useCheckout();
const portal = useBillingPortal();
const isPro = (user as any)?.subscription_status === "active";  // (extend useMe later to include this)
```

For v1, extend `frontend/lib/auth.ts` `User` type to include `subscription_status?: string` and update `/auth/me` response shape if needed.

Add the banner section:

```tsx
      {/* Subscription banner */}
      <section className={`p-4 border ${isPro ? "border-rule" : "border-accent"}`}>
        {isPro ? (
          <div className="flex items-center justify-between">
            <p className="text-sm">HUNT Pro · all agents unlocked</p>
            <button onClick={async () => {
              try { window.location.href = (await portal.mutateAsync()).url; } catch (e) { alert((e as Error).message); }
            }} className="text-sm underline">Manage subscription</button>
          </div>
        ) : (
          <div className="flex items-center justify-between gap-4">
            <p className="text-sm">You're on the free tier. Hunt + Tailor are paywalled.</p>
            <button onClick={async () => {
              try { window.location.href = (await checkout.mutateAsync()).url; } catch (e) { alert((e as Error).message); }
            }} className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition text-sm">Upgrade</button>
          </div>
        )}
      </section>
```

- [ ] Commit:
```
git add frontend/lib/billing.ts frontend/components/auth/GoogleButton.tsx frontend/app/auth/page.tsx "frontend/app/(app)/dashboard/page.tsx"
git commit -m "feat(frontend): Google sign-in button + paywall banner + Manage subscription"
```

---

### Task C2: Update User response in `/auth/me` to include subscription_status

**Files:** `backend/src/hunt/auth/schemas.py`, `backend/src/hunt/auth/router.py`, `frontend/lib/auth.ts`

- [ ] In `backend/src/hunt/auth/schemas.py`, extend `UserResponse`:
```python
class UserResponse(BaseModel):
    id: str
    email: EmailStr
    subscription_status: str = "free"
```

- [ ] In `backend/src/hunt/auth/router.py`, update calls that build `UserResponse` to pass `subscription_status=user.subscription_status`. Search for `UserResponse(id=`.

- [ ] In `frontend/lib/auth.ts`, extend `User`:
```ts
export type User = { id: string; email: string; subscription_status?: string };
```

- [ ] Update existing `/auth/me` test in `tests/test_auth.py` if it asserts exact response shape — make sure `subscription_status` field doesn't break.

- [ ] Commit:
```
git add backend/src/hunt/auth/schemas.py backend/src/hunt/auth/router.py frontend/lib/auth.ts
git commit -m "feat(auth): expose subscription_status in /auth/me response"
```

---

### Task C3: Run all tests + tag

- [ ] Full suite:
```
docker compose run --rm -e MONGODB_DB_NAME=hunt_test backend pytest -v
```
Expect ≥ 91 passed (83 prior + 2 paywall + 3 billing + a few extras).

If existing tests break because hunt/tailor now require subscription, those tests need to set `user.subscription_status = "active"` after signup. Update `tests/test_jobs_api.py` and `tests/test_apply_api.py` accordingly.

- [ ] Tag:
```
git tag -a sp9-billing-premium-auth -m "SP-9 complete: Stripe billing + Google OAuth login"
```

- [ ] Update README — SP-9 ✅, only SP-7/SP-8 deferred. Commit.

---

## Acceptance Criteria

- [ ] `pytest -v` ≥ 91 passed
- [ ] Free user hits `/jobs/hunt` → 402 Payment Required
- [ ] Active subscriber hits `/jobs/hunt` → 200/201
- [ ] `/billing/checkout` returns a Stripe Checkout URL
- [ ] Stripe webhook on `checkout.session.completed` flips `user.subscription_status` to `active`
- [ ] Google sign-in flow works end-to-end (live test with real Google OAuth client)
- [ ] Frontend paywall banner shows correct state per user

## Out of Scope

- GitHub OAuth (one-line addition later — same `Flow` pattern)
- MFA / TOTP (separate hardening pass)
- Multi-tier pricing (single $15/mo Pro tier for v1)
- Annual billing (Stripe price configures it; UI offers monthly only for v1)
- Webhook idempotency table (Stripe retries are rare; can add Redis-backed idempotency later)
