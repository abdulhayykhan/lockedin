"""`agentRuns` activity log: one record per agent run, with optional undo data."""

import contextvars
from datetime import datetime, timezone
from typing import Any, Optional

# Which key paid for the most recent LLM call in this request:
# {"llmSource": "own_primary_key" | "own_fallback_key" | "own_key" (legacy)
#  | "platform" | "platform_fallback" | "platform_privacy",
#  "llmProvider": ..., "llmModel": ...}. Set by the agent runtime and
# consumed by record_run so Activity can show own key vs fallback.
# It never carries key material.
_llm_source: contextvars.ContextVar[Optional[dict[str, Any]]] = contextvars.ContextVar(
    "lockedin_llm_source", default=None
)


def set_llm_source(source: str, provider: Optional[str] = None, model: Optional[str] = None) -> None:
    """Remember which key served the latest LLM call for Activity."""
    _llm_source.set({"llmSource": source, "llmProvider": provider, "llmModel": model})


def peek_llm_source() -> Optional[dict[str, Any]]:
    """Return the latest LLM source without consuming it."""
    value = _llm_source.get()
    return dict(value) if value else None


def _consume_llm_source() -> Optional[dict[str, Any]]:
    value = _llm_source.get()
    _llm_source.set(None)
    return value

MAX_SUMMARY_CHARS = 300


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clip(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= MAX_SUMMARY_CHARS else text[: MAX_SUMMARY_CHARS - 1] + "…"


def new_run_id(db: Any) -> str:
    """Reserve an `agentRuns` document id without writing it."""
    return db.collection("agentRuns").document().id


def record_run(
    db: Any,
    *,
    uid: str,
    uni_id: Optional[str],
    agent: str,
    trigger: str,
    input_summary: str,
    output_summary: str,
    status: str = "completed",
    undo: Optional[dict[str, Any]] = None,
    parent_run_id: Optional[str] = None,
    item_id: Optional[str] = None,
    error: Optional[str] = None,
    run_id: Optional[str] = None,
    llm_source: Optional[dict[str, Any]] = None,
) -> str:
    """Write one `agentRuns` document and return its id.

    ``status`` is ``completed``, ``failed`` or ``skipped``. A run is undoable when
    ``undo`` holds the data needed to reverse it. Pass ``run_id`` to use an id
    reserved earlier with :func:`new_run_id` (so child runs can reference it).
    """
    if status not in {"completed", "failed", "skipped"}:
        raise ValueError(f"Unknown run status: {status}")
    runs = db.collection("agentRuns")
    ref = runs.document(run_id) if run_id else runs.document()
    doc: dict[str, Any] = {
        "uid": uid,
        "uniId": uni_id,
        "agent": agent,
        "trigger": trigger,
        "inputSummary": _clip(input_summary),
        "outputSummary": _clip(output_summary),
        "status": status,
        "undoable": bool(undo) and status == "completed",
        "undone": False,
        "createdAt": utc_now(),
    }
    if undo:
        doc["undo"] = undo
    if parent_run_id:
        doc["parentRunId"] = parent_run_id
    if item_id:
        doc["itemId"] = item_id
    if error:
        doc["error"] = _clip(error)
    source = llm_source if llm_source is not None else _consume_llm_source()
    if source:
        # Only the three safe fields, even if a caller passes more.
        for field in ("llmSource", "llmProvider", "llmModel"):
            if source.get(field):
                doc[field] = source[field]
    ref.set(doc)
    return ref.id
