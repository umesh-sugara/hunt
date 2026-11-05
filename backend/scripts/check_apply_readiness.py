"""Read-only submission prerequisite checks; never performs an application."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "src"))


def _mongo_open(settings) -> tuple[bool, str]:
    from pymongo import MongoClient
    client = None
    try:
        client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=2000,
                             connectTimeoutMS=2000, socketTimeoutMS=2000)
        client.admin.command("ping")
        return True, "ping_ok"
    except Exception:
        return False, "mongo_ping_failed"
    finally:
        if client is not None:
            client.close()


def _linkedin_cookie_status(settings, user_id: str) -> tuple[bool, str]:
    directory = Path(settings.submit_cookies_dir)
    if not directory.is_absolute():
        directory = BACKEND / directory
    path = directory / user_id / "linkedin_easy_apply.json"
    try:
        if not path.is_file():
            return False, "cookie_file_missing"
        if time.time() - path.stat().st_mtime > settings.submit_cookies_max_age_days * 86400:
            return False, "cookie_file_stale"
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not isinstance(state.get("cookies"), list):
            return False, "cookie_state_invalid"
        for cookie in state["cookies"]:
            if not isinstance(cookie, dict):
                continue
            domain = str(cookie.get("domain", "")).lstrip(".").lower()
            if domain != "linkedin.com" and not domain.endswith(".linkedin.com"):
                continue
            if cookie.get("name") != "li_at" or not isinstance(cookie.get("value"), str) or not cookie["value"].strip():
                continue
            expires = cookie.get("expires")
            if isinstance(expires, bool) or not isinstance(expires, (int, float)):
                continue
            if expires == -1 or expires > time.time():
                return True, "auth_cookie_present_session_unverified"
        return False, "valid_auth_cookie_missing"
    except Exception:
        return False, "cookie_state_unreadable"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", default="u1")
    args = parser.parse_args()
    if not args.user_id or args.user_id in (".", "..") or any(c in args.user_id for c in "/\\"):
        parser.error("user-id must be a single path component")
    try:
        from hunt.config import Settings
        settings = Settings(_env_file=ROOT / ".env")
    except Exception:
        print("configuration=invalid_or_missing")
        print("submit_ready=no")
        return 1
    mongo_ok, mongo_reason = _mongo_open(settings)
    cookie_ok, cookie_reason = _linkedin_cookie_status(settings, args.user_id)
    try:
        import httpx
        response = httpx.get(f"http://127.0.0.1:{settings.backend_port}/health", timeout=2)
        health_ok = response.status_code == 200 and response.json() == {"status": "ok"}
    except Exception:
        health_ok = False
    identity_ok = args.user_id != "u1"
    print(f"configured_mongo={'ok' if mongo_ok else 'failed'} ({mongo_reason})")
    print(f"linkedin_storage_state={'ok' if cookie_ok else 'failed'} ({cookie_reason})")
    print(f"backend_health={'ok' if health_ok else 'unavailable'}")
    print(f"identity={'explicit' if identity_ok else 'placeholder_u1_use_actual_user_id'}")
    ready = mongo_ok and cookie_ok and health_ok and identity_ok
    print(f"prerequisites_ready={'yes' if ready else 'no'}")
    print("submission_gates=unverified (persona, job, critic, review, active hours, rate limits, live login, selectors)")
    print(f"submit_ready={'prerequisites_only' if ready else 'no'}")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
