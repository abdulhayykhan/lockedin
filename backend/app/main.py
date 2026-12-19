"""FastAPI application entrypoint for lockedin."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.auth import init_firebase
from app.config import get_settings
from app.routers import account, admin, agents, assistant, auth, bootstrap, feedback, finals_prep, groups, safety, sections, social, study, tenants, tracker, vault, waitlist

settings = get_settings()
init_firebase()
_quota_blocked_until: datetime | None = None
_quota_detail = ""


def clear_quota_breaker() -> None:
    global _quota_blocked_until, _quota_detail
    _quota_blocked_until = None
    _quota_detail = ""

app = FastAPI(
    title="lockedin API",
    description="FastAPI + Google ADK multi-agent backend for lockedin",
    version="0.2.0",
)

# Explicit CORS allowlist only. Never fall back to "*": with credentials
# enabled a wildcard would let any website call the API as a signed-in user.
# FRONTEND_ORIGIN may add extra origins, but cannot widen this to a wildcard.
DEFAULT_ALLOWED_ORIGINS = [
    "https://lockedin-khi.vercel.app",
    "https://lockedin-karachi-2026.web.app",
    "https://lockedin-karachi-2026.firebaseapp.com",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
]
_extra_origins = [
    origin.strip()
    for origin in settings.frontend_origin.split(",")
    if origin.strip() and origin.strip() != "*"
]
allowed_origins = list(dict.fromkeys(DEFAULT_ALLOWED_ORIGINS + _extra_origins))
# Compress JSON payloads (vault, deadline and feed lists) on the wire.
@app.middleware("http")
async def api_cache_headers(request, call_next):
    response = await call_next(request)
    public_api = {"/api/health", "/api/tenants/universities"}
    if request.url.path.startswith("/api/") and request.url.path not in public_api:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(Exception)
async def quota_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Turn Firestore daily-quota exhaustion into an honest 503.

    Spark reads reset at midnight Pacific. Students should see that the
    free daily limit is used up and when it returns, not a generic
    account-check failure they keep retrying against.
    """
    name = type(exc).__name__
    text = str(exc)
    if name == "ResourceExhausted" or "RESOURCE_EXHAUSTED" in text or "Quota exceeded" in text:
        global _quota_blocked_until, _quota_detail
        pacific = ZoneInfo("America/Los_Angeles")
        karachi = ZoneInfo("Asia/Karachi")
        now_pt = datetime.now(pacific)
        reset_pt = datetime.combine(now_pt.date() + timedelta(days=1), time.min, tzinfo=pacific)
        reset_pkt = reset_pt.astimezone(karachi).strftime("%d %b %Y, %I:%M %p PKT")
        _quota_blocked_until = reset_pt.astimezone(ZoneInfo("UTC"))
        _quota_detail = (
            "lockedin has used today's free data limit. "
            f"Please try again after {reset_pkt}. You have not been signed out."
        )
        retry_after = max(60, int((_quota_blocked_until - datetime.now(ZoneInfo("UTC"))).total_seconds()))
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": str(retry_after)},
            content={"detail": _quota_detail},
        )
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.middleware("http")
async def quota_circuit_breaker(request, call_next):
    # Once Firestore says the daily quota is gone, stop spending requests
    # against it from this warm instance until the reset. Health stays up.
    if (
        _quota_blocked_until is not None
        and datetime.now(ZoneInfo("UTC")) < _quota_blocked_until
        and request.url.path.startswith("/api/")
        and request.url.path != "/api/health"
    ):
        retry_after = max(60, int((_quota_blocked_until - datetime.now(ZoneInfo("UTC"))).total_seconds()))
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": str(retry_after)},
            content={"detail": _quota_detail},
        )
    return await call_next(request)


app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(tenants.router)
app.include_router(vault.router)
app.include_router(tracker.router)
app.include_router(study.router)
app.include_router(sections.router)
app.include_router(groups.router)
app.include_router(social.router)
app.include_router(agents.router)
app.include_router(safety.router)
app.include_router(admin.router)
app.include_router(account.router)
app.include_router(assistant.router)
app.include_router(bootstrap.router)
app.include_router(feedback.router)
app.include_router(waitlist.router)
app.include_router(finals_prep.router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Health check endpoint for Vercel and local verification."""
    return {
        "status": "ok",
        "service": "lockedin-api",
        "project": settings.firebase_project_id,
    }

