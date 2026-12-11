"""Per-user in-memory rate limiting for LLM-backed routes.

Free-tier Gemini/Groq quota is shared by every student, so one user (or a
bot with a stolen token) must not be able to burn the whole day's quota.
This is a sliding-window limiter keyed by authenticated user id.

Note: state is per-process. On Vercel each warm function instance keeps its
own counters, so the effective limit is approximate, but it still stops
single-instance abuse loops, which is the realistic quota risk here.
"""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import Depends, HTTPException, status

from app.auth import CurrentUser, get_current_user
from app.config import get_settings

# uid -> timestamps (monotonic seconds) of recent LLM requests.
_buckets: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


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
        bucket = _buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return max(1.0, bucket[0] + window_seconds - current)
        bucket.append(current)
        return None


async def enforce_llm_rate_limit(
    user: CurrentUser = Depends(get_current_user),
) -> None:
    """FastAPI dependency: 429 when the user exceeds the LLM request budget.

    Default budget is 30 LLM-backed requests per user per 10 minutes,
    configurable via LLM_RATE_LIMIT_REQUESTS / LLM_RATE_LIMIT_WINDOW_SECONDS.
    """
    settings = get_settings()
    retry_after = check_rate_limit(
        user.uid,
        settings.llm_rate_limit_requests,
        settings.llm_rate_limit_window_seconds,
    )
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many AI requests. Please wait a bit and try again.",
            headers={"Retry-After": str(int(retry_after) + 1)},
        )
