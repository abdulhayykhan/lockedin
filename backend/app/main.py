"""FastAPI application entrypoint for lockedin."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import init_firebase
from app.config import get_settings
from app.agents.orchestrator import run_test_agent
from app.routers import agents, auth, groups, sections, social, study, tenants, tracker, vault

settings = get_settings()
init_firebase()

app = FastAPI(
    title="lockedin API",
    description="FastAPI + Google ADK multi-agent backend for lockedin",
    version="0.2.0",
)

allowed_origins = [origin.strip() for origin in settings.frontend_origin.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins or ["*"],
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


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Health check endpoint for Cloud Run and local verification."""
    return {
        "status": "ok",
        "service": "lockedin-api",
        "project": settings.firebase_project_id,
    }


@app.get("/api/agents/test")
async def test_agent() -> dict[str, str]:
    """Run a minimal Google ADK Orchestrator check for Phase 0 verification."""
    reply = await run_test_agent()
    return {
        "status": "ok",
        "agent": "orchestrator",
        "model": settings.gemini_fast_model,
        "reply": reply,
    }
