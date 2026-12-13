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
    # Empty by default: /api/jobs/* refuse every call until SCHEDULER_SECRET or CRON_SECRET (16+ chars) is set.
    scheduler_secret: str = ""
    cron_secret: str = ""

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
