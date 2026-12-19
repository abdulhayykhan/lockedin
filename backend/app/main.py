"""FastAPI application entrypoint for lockedin."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.config import get_settings
from app.routers import account, admin, agents, assistant, auth, bootstrap, feedback, finals_prep, groups, safety, sections, social, study, tenants, tracker, vault, waitlist

settings = get_settings()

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
    "https://lockedin-khi.web.app",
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
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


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
        "database": "supabase",
    }

