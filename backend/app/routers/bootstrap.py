"""Aggregated first-load payloads so pages make one API call, not many.

Each dashboard panel used to be its own authenticated request: six function
invocations, six token verifications, six profile loads. The bootstrap runs
the same handlers server-side in parallel threads (their Firestore reads are
blocking) and returns one payload with per-panel errors isolated, matching
the frontend's previous Promise.allSettled behaviour.
"""

import asyncio
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user, get_db
from app.routers import account, study, tracker

router = APIRouter(prefix="/api", tags=["bootstrap"])


async def _panel(coro_factory: Callable[[], Awaitable[Any]]) -> Any:
    # Handlers are async in signature but their Firestore reads block, so run
    # each on its own thread; gather alone would serialise them.
    try:
        return await asyncio.to_thread(lambda: asyncio.run(coro_factory()))
    except Exception as exc:  # noqa: BLE001 - one panel must not sink the page
        detail = getattr(exc, "detail", None) or "request failed"
        return {"error": str(detail)}


@router.get("/dashboard/bootstrap")
async def dashboard_bootstrap(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Deadlines, plan, notifications, activation, weak topics, rollover."""
    deadlines, plan, notifications, activation, weak, rollover = await asyncio.gather(
        _panel(lambda: tracker.get_deadlines(user=user, db=db)),
        _panel(lambda: tracker.get_study_plan(user=user, db=db)),
        _panel(lambda: tracker.list_notifications(user=user, db=db)),
        _panel(lambda: tracker.get_activation_checklist(user=user, db=db)),
        _panel(lambda: study.get_weak_topics(user=user, db=db)),
        _panel(lambda: account.rollover_status(user=user, db=db)),
    )
    return {
        "deadlines": deadlines,
        "plan": plan,
        "notifications": notifications,
        "activation": activation,
        "weakTopics": weak,
        "rollover": rollover,
    }
