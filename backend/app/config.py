"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the lockedin backend."""

    google_api_key: str = ""
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_pro_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    groq_api_key: str = ""
    groq_fallback_model: str = "openai/gpt-oss-20b"
    embed_dimensions: int = 768

    # Largest vault upload accepted (signed direct upload to Supabase Storage).
    max_upload_mb: int = 30
    # Per-student logical storage quota (own vault items) and caps on
    # signed-upload reservations that have not been ingested yet, so one
    # account cannot fill the shared bucket with orphaned objects.
    max_user_storage_mb: int = 500
    max_pending_uploads: int = 10
    pending_upload_ttl_seconds: int = 7200
    # Number of trusted reverse-proxy hops in front of the API (Vercel
    # edge = 1). The client IP is read that many entries from the end of
    # X-Forwarded-For; entries a client prepends itself are ignored.
    # 0 means trust no forwarding headers at all.
    trusted_proxy_hops: int = 1

    # Supabase Storage holds uploaded files in a private bucket, because
    # Firebase Cloud Storage now requires the Blaze plan. Server-side only.
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "lockedin-vault"

    firebase_project_id: str = "lockedin-karachi-2026"
    storage_bucket: str = "lockedin-karachi-2026.firebasestorage.app"
    # Optional JSON string for non-GCP hosts (Render, Koyeb, Railway); uses ADC when empty.
    firebase_service_account_json: str = ""

    # Extra CORS origins (comma-separated) on top of the built-in allowlist in
    # app/main.py (production Vercel domain, Firebase Hosting mirror, localhost).
    frontend_origin: str = "http://localhost:5500"

    # Per-user budget for LLM-backed routes (see app/rate_limit.py).
    # Set LLM_RATE_LIMIT_REQUESTS=0 to disable.
    llm_rate_limit_requests: int = 30
    llm_rate_limit_window_seconds: int = 600
    # BYOK Personal AI Assistant: base64 for 32 random bytes, server-side
    # only. Empty disables connecting a personal key; platform AI is
    # unaffected. Own-key AI actions get a higher safety budget because
    # they spend the student's provider quota, not the platform quota.
    byok_encryption_key: str = ""
    byok_rate_limit_requests: int = 120
    # Empty by default: /api/jobs/* refuse every call until SCHEDULER_SECRET or CRON_SECRET (16+ chars) is set.
    scheduler_secret: str = ""
    cron_secret: str = ""
    # Scheduled planner/reminder jobs process onboarded users in pages
    # ordered by user id, looping page after page inside one cron call
    # until every user is done or the time budget is spent, then
    # resuming from a stored cursor on the next call. The page size is
    # only the query batch, not a per-day cap: the planner page stays
    # small because a changed plan costs an LLM call per student, while
    # the reminder page can be larger because reminders are
    # deterministic. The budget stops new users starting so one cron
    # call cannot run into the platform function timeout and lose the
    # rest.
    job_page_size: int = 25
    job_reminder_page_size: int = 200
    job_time_budget_seconds: float = 240.0
    # How long a dashboard/plan fetch spends on a synchronous lazy
    # rebuild of a stale plan before giving up for that fetch and
    # returning the stale plan. The rebuild never continues in a
    # background thread after the response, because a serverless
    # instance may freeze once the response is sent; the plan stays
    # stale and the next fetch, or the daily planner job, retries it.
    # Kept under the dashboard bootstrap panel timeout so the panel
    # degrades, not errors. 0 skips the lazy rebuild on fetch.
    lazy_plan_rebuild_timeout_seconds: float = 6.0

    # Direct SMTP for 6-digit university email verification codes (falls back to Firebase email link if unset).
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "ssl"  # "ssl" (465) or "starttls" (587)
    otp_ttl_seconds: int = 600
    otp_resend_cooldown_seconds: int = 45
    otp_max_attempts: int = 5
    otp_ip_max_per_hour: int = 20
    otp_ip_window_seconds: int = 3600
    otp_verify_ip_max_per_hour: int = 60
    # Per-recipient OTP caps (rolling windows, hashed recipient key), so
    # rotating IPs cannot bomb one inbox. 0 disables a cap.
    otp_recipient_max_per_hour: int = 5
    otp_recipient_max_per_day: int = 10
    # Global daily circuit breaker for all SMTP email (OTP, deadline
    # reminders, CR conflict alerts), counted per UTC day in Firestore.
    # Keeps a shared free-tier mailbox under its provider quota with
    # headroom. 0 disables the breaker.
    email_global_daily_limit: int = 240
    # Optional Cloudflare Turnstile bot check on OTP send-code. Empty
    # (the default) disables it and sign-in works as before. Set both
    # keys to enable: the secret stays server-side, the site key is
    # public and served to the login page. Related env-only knobs:
    # EMAIL_REMINDER_RESERVE_DAILY, OTP_TRUSTED_RECIPIENT_DAYS,
    # OTP_TRUSTED_RECIPIENT_CAP_MULTIPLIER,
    # MODERATION_CLEAN_SAMPLE_PERCENT, AI_GLOBAL_DAILY_LIMIT,
    # MODERATION_GLOBAL_DAILY_RESERVE.
    turnstile_secret_key: str = ""
    turnstile_site_key: str = ""
    # Server secret keying the OTP HMAC. Empty falls back to other
    # server-only secrets (SMTP password, scheduler/cron/BYOK secrets);
    # OTP issue refuses to run with no secret available at all.
    otp_hmac_secret: str = ""

    # Admin surface allowlists (comma-separated verified university emails).
    # Platform admins see every tenant; university admins only their own.
    # The existing Firestore roles platform_admin / university_admin also
    # grant the same scopes. Empty allowlists grant nobody by email.
    platform_admin_emails: str = ""
    university_admin_emails: str = ""

    # Moderation queue response expectation shown to reporters and admins.
    moderation_response_hours: int = 72
    moderation_urgent_response_hours: int = 24
    # Separate per-user budget for LLM moderation checks, so chat and
    # posts never eat the student's own AI budget (and vice versa).
    # Charged only when the LLM actually runs: clean chat from an
    # established sender passes a deterministic prefilter for free.
    # 0 disables the cap.
    moderation_rate_limit_requests: int = 120
    moderation_rate_limit_window_seconds: int = 600
    # Accounts younger than this always get LLM moderation on chat,
    # DMs, comments and posts, even when the prefilter is clean.
    moderation_new_sender_days: int = 7

    # Semester rollover can be undone for this many days after confirming.
    rollover_undo_days: int = 14

    # Link curation fetch limits (SSRF-guarded; see services/link_curation.py).
    link_fetch_enabled: bool = True
    link_fetch_timeout_seconds: float = 6.0
    link_fetch_max_bytes: int = 512 * 1024
    link_fetch_max_redirects: int = 3

    # Web Push (VAPID). Push stays off until an operator generates a key
    # pair and sets these in the deployment environment; see
    # docs/ADMIN-AND-SAFETY.md. The private key is server-side only.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""
    push_max_per_user_per_day: int = 20

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
