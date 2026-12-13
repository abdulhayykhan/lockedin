"""Per-user in-memory rate limiting for LLM-backed routes.

Free-tier Gemini/Groq quota is shared by every student, so one user (or a
bot with a stolen token) must not be able to burn the whole day's quota.
This is a sliding-window limiter keyed by authenticated user id.

Note: state is per-process. On Vercel each warm function instance keeps its
own counters, so the effective limit is approximate, but it still stops
single-instance abuse loops, which is the realistic quota risk here.
"""

import time
from datetime import datetime, timedelta, timezone
from collections import defaultdict, deque
from threading import Lock

from fastapi import Depends, HTTPException, status

from typing import Any

from app.auth import CurrentUser, get_current_user, get_db
from app.config import get_settings

# uid -> timestamps (monotonic seconds) of recent LLM requests.
_buckets: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()
# Sweep stale keys once the map grows past this, so one-off keys
# (report:<uid>, export:<uid>, ...) cannot grow memory without bound
# on a long-lived warm instance.
_MAX_BUCKETS = 4096
# Longest window any caller uses; entries older than this are dead.
_MAX_WINDOW_SECONDS = 86400


def reset_rate_limits() -> None:
    """Clear all counters. Used by tests to isolate cases."""
    with _lock:
        _buckets.clear()


def check_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int,
    now: float | None = None,
) -> float | None:
    """Record a request for ``key`` if allowed.

    Returns ``None`` when the request is allowed, otherwise the number of
    seconds the caller should wait before retrying.
    """
    if max_requests <= 0:
        return None  # Limiter disabled via configuration.
    current = time.monotonic() if now is None else now
    cutoff = current - window_seconds
    with _lock:
        if len(_buckets) > _MAX_BUCKETS:
            _sweep_locked(current)
        bucket = _buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return max(1.0, bucket[0] + window_seconds - current)
        bucket.append(current)
        return None


def _sweep_locked(current: float) -> None:
    """Drop buckets whose newest entry is older than any window. Caller holds _lock."""
    horizon = current - _MAX_WINDOW_SECONDS
    stale = [k for k, b in _buckets.items() if not b or b[-1] <= horizon]
    for key in stale:
        del _buckets[key]


def bucket_count() -> int:
    """Live bucket count, for tests and diagnostics."""
    with _lock:
        return len(_buckets)


def write_rate_limit(action: str, max_requests: int = 120, window_seconds: int = 600):
    """FastAPI dependency factory: per-user cap on a non-LLM write action.

    Deterministic writes (likes, invites, toggles, claims) never charge
    the AI budget, but they still need an abuse ceiling so one account
    cannot loop notifications, memberships, or Firestore writes.
    """

    async def _dependency(user: CurrentUser = Depends(get_current_user)) -> None:
        retry_after = check_rate_limit(
            f"write:{action}:{user.uid}", max_requests, window_seconds
        )
        if retry_after is not None:
            wait = int(retry_after) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many actions in a short time. Try again shortly.",
                headers={"Retry-After": str(wait)},
            )

    return _dependency


def _raise_budget_paused(retry_after: float) -> None:
    wait = int(retry_after) + 1
    reset_at = datetime.now(timezone.utc) + timedelta(seconds=wait)
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "AI budget paused: you have used your AI actions for this "
            f"window. It frees up in about {wait} seconds "
            f"(around {reset_at.strftime('%H:%M')} UTC). Nothing was lost; "
            "non-AI parts of lockedin still work."
        ),
        headers={"Retry-After": str(wait)},
    )


def enforce_platform_fallback_budget(uid: str) -> None:
    """Charge one platform-budget action for a BYOK fallback call.

    A connected key gets its own, higher route budget because it spends
    the student's provider quota. The moment a call falls back to the
    shared platform keys it must also fit the normal platform budget,
    so a revoked or exhausted personal key cannot bypass that limit.
    """
    settings = get_settings()
    retry_after = check_rate_limit(
        uid,
        settings.llm_rate_limit_requests,
        settings.llm_rate_limit_window_seconds,
    )
    if retry_after is not None:
        _raise_budget_paused(retry_after)


async def enforce_llm_rate_limit(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> None:
    """FastAPI dependency: 429 when the user exceeds the LLM request budget.

    Default platform budget is 30 LLM-backed requests per user per 10
    minutes, configurable via LLM_RATE_LIMIT_REQUESTS /
    LLM_RATE_LIMIT_WINDOW_SECONDS. A student with a connected personal
    key (BYOK) gets a separate, higher safety budget
    (BYOK_RATE_LIMIT_REQUESTS) for actions their own key pays for;
    platform fallback calls are charged to the platform budget by the
    agent runtime. Moderation always runs on platform keys.
    """
    settings = get_settings()
    bucket = user.uid
    limit = settings.llm_rate_limit_requests
    # Manual call sites pass only the user; db is then the Depends marker.
    real_db = db if hasattr(db, "collection") else None
    if real_db is not None:
        from app.services import byok

        if byok.has_connected_key(real_db, user.uid):
            bucket = f"byok:{user.uid}"
            limit = settings.byok_rate_limit_requests
    retry_after = check_rate_limit(
        bucket,
        limit,
        settings.llm_rate_limit_window_seconds,
    )
    if retry_after is not None:
        _raise_budget_paused(retry_after)


def budget_status(key: str, max_requests: int, window_seconds: int,
                  now: float | None = None) -> dict:
    """Peek at the remaining AI budget without consuming any of it.

    Approximate by design: counters are per process, so on Vercel the real
    allowance can be a little higher. The hint says "about" for that reason.
    """
    if max_requests <= 0:
        return {"limit": None, "remaining": None, "windowSeconds": window_seconds,
                "resetAt": None, "resetInSeconds": None,
                "note": "AI budget limiting is off right now."}
    current = time.monotonic() if now is None else now
    cutoff = current - window_seconds
    with _lock:
        bucket = _buckets.get(key) or deque()
        recent = [t for t in bucket if t > cutoff]
        if key in _buckets and not recent:
            del _buckets[key]  # peeking also cleans up dead keys
    remaining = max(0, max_requests - len(recent))
    reset_in = None
    reset_at = None
    if recent:
        reset_in = max(0, int(recent[0] + window_seconds - current) + 1)
        reset_at = (datetime.now(timezone.utc) + timedelta(seconds=reset_in)).isoformat()
    minutes = max(1, round(window_seconds / 60))
    return {
        "limit": max_requests,
        "remaining": remaining,
        "windowSeconds": window_seconds,
        "resetAt": reset_at,
        "resetInSeconds": reset_in,
        "note": (
            f"About {remaining} of {max_requests} AI actions left in this "
            f"{minutes}-minute window."
            + (f" The window starts freeing up in about {reset_in} seconds."
               if remaining == 0 and reset_in else "")
        ),
    }
