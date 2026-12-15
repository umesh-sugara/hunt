from functools import lru_cache
from pathlib import Path

from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# backend/ (src/hunt/config.py -> parents[2]): relative data paths resolve here, never against the cwd.
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", env_file_encoding="utf-8", extra="ignore")

    mongodb_uri: str = Field(..., alias="MONGODB_URI")
    mongodb_db_name: str = Field("hunt_platform", alias="MONGODB_DB_NAME")

    anthropic_api_key: str = Field("", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field("claude-sonnet-4-6", alias="ANTHROPIC_MODEL")

    auth_secret: str = Field(..., alias="AUTH_SECRET")
    auth_session_days: int = Field(30, alias="AUTH_SESSION_DAYS")
    auth_cookie_secure: bool = Field(False, alias="AUTH_COOKIE_SECURE")

    frontend_base_url: HttpUrl = Field("http://localhost:3000", alias="FRONTEND_BASE_URL")

    @field_validator("frontend_base_url")
    @classmethod
    def validate_frontend_origin(cls, value):
        if value.username or value.password or value.path not in (None, "", "/") or value.query is not None or value.fragment is not None:
            raise ValueError("FRONTEND_BASE_URL must be an HTTP(S) origin without credentials, path, query or fragment")
        return value

    @field_validator("submit_stop_file", "submit_screenshot_dir", "submit_cookies_dir")
    @classmethod
    def resolve_submit_paths(cls, value: str) -> str:
        """Cwd-independent: a relative path resolves against BACKEND_ROOT, an absolute one wins as given."""
        path = Path(value)
        return str(path if path.is_absolute() else BACKEND_ROOT / path)

    backend_port: int = Field(8005, alias="BACKEND_PORT")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:3001",
        ],
        alias="CORS_ORIGINS",
    )

    persona_dir: str = Field("data/persona", alias="PERSONA_DIR")
    github_token: str = Field("", alias="GITHUB_TOKEN")

    embedding_model: str = Field("BAAI/bge-small-en-v1.5", alias="EMBEDDING_MODEL")
    embedding_cache_dir: str = Field("data/models", alias="EMBEDDING_CACHE_DIR")

    gemini_api_key: str = Field("", alias="GEMINI_API_KEY")
    gemini_model_fast: str = Field("gemini-2.0-flash", alias="GEMINI_MODEL_FAST")
    gemini_model_deep: str = Field("gemini-2.0-pro", alias="GEMINI_MODEL_DEEP")
    # Fallback when Gemini is out of quota or down: a local (or Ollama-cloud) model; "" turns it off.
    ollama_model: str = Field("qwen3:8b", alias="OLLAMA_MODEL")
    ollama_url: str = Field("http://localhost:11434", alias="OLLAMA_URL")
    # File-queue bridge: when set, Gemini-limit calls are written here as <id>.req.json and answered by a
    # Claude Code session writing <id>.resp.json. Takes priority over Ollama and Anthropic.
    llm_bridge_dir: str = Field("", alias="LLM_BRIDGE_DIR")
    llm_bridge_timeout_seconds: float = Field(900.0, alias="LLM_BRIDGE_TIMEOUT_SECONDS")

    google_client_id: str = Field("", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field("", alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        "http://localhost:8005/email/oauth/callback",
        alias="GOOGLE_REDIRECT_URI",
    )
    email_poll_minutes: int = Field(120, alias="EMAIL_POLL_MINUTES")

    submit_stop_file: str = Field("data/STOP", alias="SUBMIT_STOP_FILE", validate_default=True)
    submit_screenshot_dir: str = Field("data/screenshots", alias="SUBMIT_SCREENSHOT_DIR", validate_default=True)
    # Cwd-independent: the worker runs from the repo root, the cookie files live in backend/data/cookies.
    submit_cookies_dir: str = Field("data/cookies", alias="SUBMIT_COOKIES_DIR", validate_default=True)
    submit_cookies_max_age_days: int = Field(30, alias="SUBMIT_COOKIES_MAX_AGE_DAYS")
    # form_fill_only (default, safe) | auto_submit (opt-in, ToS-violating)
    submit_mode: str = Field("form_fill_only", alias="SUBMIT_MODE")
    submit_handoff_seconds: int = Field(300, ge=0, le=900, alias="SUBMIT_HANDOFF_SECONDS")
    # Hosted ATS (Greenhouse/Lever/Ashby): with SUBMIT_MODE=auto_submit, also press the final
    # Submit and answer required free-text questions. Off = hand the final click to a human.
    ats_auto_submit: bool = Field(False, alias="ATS_AUTO_SUBMIT")
    # Comma-separated platforms that are never shortlisted, prepared or submitted (e.g. "naukri,foundit").
    # Names as in submit/safety/rate_limiter.py DAILY_CAPS; "linkedin" also matches linkedin_easy_apply.
    submit_disabled_platforms: str = Field("", alias="SUBMIT_DISABLED_PLATFORMS")
    # Contact facts the ATS forms may ask for (kept in .env, never in git). Empty = park the form.
    applicant_phone: str = Field("", alias="APPLICANT_PHONE")
    applicant_linkedin_url: str = Field("", alias="APPLICANT_LINKEDIN_URL")
    # GitHub profile for forms. Empty (default) parks GitHub fields until Umesh picks which profile to show (resume lists umeshsugara-ai).
    applicant_github_url: str = Field("", alias="APPLICANT_GITHUB_URL")
    # Outreach ledger (data/outreach/ledger.csv when empty): jobs applied to there are never re-applied.
    outreach_ledger_path: str = Field("", alias="OUTREACH_LEDGER_PATH")
    # Approved packets a platform needs before it may submit without review (0 = no review ramp).
    review_threshold: int = Field(10, ge=0, alias="REVIEW_THRESHOLD")
    # Off by default (Umesh 2026-11-06): above-level roles are ranked lower, not sent to a person.
    level_gate_enabled: bool = Field(False, alias="LEVEL_GATE_ENABLED")
    daily_worker_enabled: bool = Field(False, alias="DAILY_WORKER_ENABLED")
    daily_poll_seconds: int = Field(30, ge=5, le=300, alias="DAILY_POLL_SECONDS")
    # Jobs taken from each source per discovery run (ATS boards return thousands).
    daily_per_source_limit: int = Field(2000, ge=1, alias="DAILY_PER_SOURCE_LIMIT")
    # Continuous mode (Umesh 2026-11-06): a new cycle every DAILY_POLL_SECONDS instead of one run a
    # day; with SUBMIT_MODE=auto_submit each cycle shortlists and submits, not just prepares.
    daily_continuous: bool = Field(False, alias="DAILY_CONTINUOUS")
    daily_cycle_timeout_seconds: int = Field(900, ge=60, alias="DAILY_CYCLE_TIMEOUT_SECONDS")
    daily_discovery_minutes: int = Field(30, ge=0, alias="DAILY_DISCOVERY_MINUTES")   # continuous: 0 = every cycle

    stripe_secret_key: str = Field("", alias="STRIPE_SECRET_KEY")
    stripe_price_id: str = Field("", alias="STRIPE_PRICE_ID")
    stripe_webhook_secret: str = Field("", alias="STRIPE_WEBHOOK_SECRET")
    stripe_success_url: str = Field("http://localhost:3001/dashboard?upgraded=1", alias="STRIPE_SUCCESS_URL")
    stripe_cancel_url: str = Field("http://localhost:3001/dashboard?upgrade_cancelled=1", alias="STRIPE_CANCEL_URL")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
