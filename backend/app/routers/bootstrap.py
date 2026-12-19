"""Aggregated first-load payloads so pages make one API call, not many.

Each dashboard panel used to be its own authenticated request: six function
invocations, six token verifications, six profile loads. The bootstrap runs
the same handlers server-side in parallel threads (their Firestore reads are
blocking) and returns one payload with per-panel errors isolated, matching
the frontend's previous Promise.allSettled behaviour.

Every panel has a hard timeout: one slow panel returns an error entry
instead of holding the whole dashboard hostage, and per-panel timings are
logged so a slow panel is identifiable from function logs.
"""

import asyncio
import copy
import logging
import time
from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user, get_db
from app.routers import account, study, tracker
from app.services import finals_prep
from app.services.vault_store import load_profile

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["bootstrap"])

PANEL_TIMEOUT_SECONDS = 8.0
_BOOT_CACHE: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}
_BOOT_TTL = 60.0


async def _panel(name: str, coro_factory: Callable[[], Awaitable[Any]]) -> Any:
    # Handlers are async in signature but their Firestore reads block, so run
    # each on its own thread; gather alone would serialise them.
    started = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(lambda: asyncio.run(coro_factory())),
            timeout=PANEL_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        logger.warning(
            "dashboard bootstrap panel %s timed out after %.1fs",
            name,
            PANEL_TIMEOUT_SECONDS,
        )
        return {"error": "timed out, reload to try again"}
    except Exception as exc:  # noqa: BLE001 - one panel must not sink the page
        detail = getattr(exc, "detail", None) or "request failed"
        logger.warning("dashboard bootstrap panel %s failed: %s", name, detail)
        return {"error": str(detail)}
    logger.info(
        "dashboard bootstrap panel %s took %.0fms",
        name,
        (time.perf_counter() - started) * 1000,
    )
    return result


@router.get("/dashboard/bootstrap")
async def dashboard_bootstrap(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Deadlines, plan, notifications, activation, weak topics, rollover."""
    cache_key = (id(db), user.uid)
    cached = _BOOT_CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    started = time.perf_counter()
    try:
        profile = load_profile(db, user.uid)
    except Exception:  # noqa: BLE001 - panels below surface the real error
        profile = None
    if finals_prep.automatic_sections_paused(profile):
        # Temporary finals pause: do not even load the automatic
        # panels (loading the plan could lazily rebuild it). Their
        # stored data is untouched and returns after finals.
        activation, rollover = await asyncio.gather(
            _panel("activation", lambda: tracker.get_activation_checklist(user=user, db=db)),
            _panel("rollover", lambda: account.rollover_status(user=user, db=db)),
        )
        result = {
            "deadlines": {"deadlines": [], "conflicts": [], "clashWarnings": [], "paused": True},
            "plan": {"plan": {"tasks": []}, "paused": True},
            "notifications": {"notifications": [], "paused": True},
            "activation": activation,
            "weakTopics": {"courses": [], "paused": True},
            "rollover": rollover,
            "automaticSectionsPaused": True,
        }
        _BOOT_CACHE[cache_key] = (time.monotonic() + _BOOT_TTL, copy.deepcopy(result))
        return result
    deadlines, plan, notifications, activation, weak, rollover = await asyncio.gather(
        _panel("deadlines", lambda: tracker.get_deadlines(user=user, db=db)),
        _panel("plan", lambda: tracker.get_study_plan(user=user, db=db)),
        _panel("notifications", lambda: tracker.list_notifications(user=user, db=db)),
        _panel("activation", lambda: tracker.get_activation_checklist(user=user, db=db)),
        _panel("weakTopics", lambda: study.get_weak_topics(user=user, db=db)),
        _panel("rollover", lambda: account.rollover_status(user=user, db=db)),
    )
    logger.info(
        "dashboard bootstrap total %.0fms", (time.perf_counter() - started) * 1000
    )
    result = {
        "deadlines": deadlines,
        "plan": plan,
        "notifications": notifications,
        "activation": activation,
        "weakTopics": weak,
        "rollover": rollover,
    }
    if len(_BOOT_CACHE) > 256:
        _BOOT_CACHE.clear()
    _BOOT_CACHE[cache_key] = (time.monotonic() + _BOOT_TTL, copy.deepcopy(result))
    return result
