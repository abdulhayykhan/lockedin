"""Personal AI Assistant routes: BYOK key management and grounded chat.

Key endpoints require a verified signed-in student but not completed
onboarding, because connecting a key is an optional final onboarding
step. Chat requires an onboarded profile and reuses the Study tutor
retrieval path, so tenant and visibility isolation are identical: only
the student's own material, their section material and university
material can ever reach the model, whichever key pays for the call.
"""

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from app.services.document_store import FieldFilter
from pydantic import BaseModel, Field

from app.agents import personal_assistant
from app.agents.runs import peek_llm_source, record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.rate_limit import check_rate_limit, enforce_llm_rate_limit
from app.services import byok, retrieval, tracker_service
from app.services.user_flow import contributor_name_for
from app.services.vault_store import load_profile, load_user_courses

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


def _reconciled(db, profile, uid):
    from app.agents.section_sync import reconciled_section_ids

    return reconciled_section_ids(db, profile, uid)

MAX_STORED_MESSAGES = 50


class ConnectKeyRequest(BaseModel):
    """Input to PUT /api/assistant/key. The key is never echoed back."""

    provider: str = Field(..., max_length=40)
    model: Optional[str] = Field(default=None, max_length=120)
    apiKey: str = Field(..., min_length=10, max_length=512)
    slot: Literal["primary", "fallback"] = "primary"


class ChatRequest(BaseModel):
    """Input to POST /api/assistant/chat."""

    message: str = Field(..., min_length=1, max_length=2000)
    conversationId: Optional[str] = Field(default=None, max_length=80)
    courseId: Optional[str] = Field(default=None, max_length=40)
    includeArchive: bool = False


def _byok_http(exc: byok.ByokError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/status")
async def assistant_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Connected-key status plus the provider catalog. No key material."""
    return byok.public_status(db, user.uid)


@router.put("/key")
async def connect_key(
    req: ConnectKeyRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Test a personal key with one minimal provider call, then save it encrypted."""
    if check_rate_limit(f"byok-test:{user.uid}", 10, 600) is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many key tests in a short time. Wait a few minutes and try again.",
        )
    try:
        model = byok.validate_selection(req.provider, req.model)
        api_key = byok.validate_key_shape(req.apiKey)
        if not byok.encryption_configured():
            raise byok.ByokError(
                "Connecting your own key is not available right now. "
                "lockedin platform AI still works.",
                code="encryption_not_configured",
                status_code=503,
            )
        await byok.test_key(req.provider, model, api_key)
    except byok.ByokError as exc:
        raise _byok_http(exc) from exc
    profile_snap = db.collection("users").document(user.uid).get()
    profile = profile_snap.to_dict() if profile_snap.exists else {}
    saved = byok.save_credential(
        db,
        uid=user.uid,
        uni_id=(profile or {}).get("uniId") or user.uni_id,
        provider=req.provider,
        model=model,
        api_key=api_key,
        slot=req.slot,
    )
    record_run(
        db,
        uid=user.uid,
        uni_id=(profile or {}).get("uniId") or user.uni_id,
        agent="Personal Assistant",
        trigger="assistant.key.connect",
        input_summary=f"Connected {req.slot} {req.provider} key ending {api_key[-4:]}",
        output_summary=(
            f"Using {model} as the {req.slot} key for personal AI actions; "
            "routing is primary key, then fallback key, then lockedin platform AI"
        ),
        llm_source={},
    )
    return saved


@router.delete("/key")
async def disconnect_key(
    slot: Literal["primary", "fallback"] = "primary",
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Delete one key slot, keeping the other key working."""
    existed = byok.delete_credential(db, user.uid, slot)
    profile_snap = db.collection("users").document(user.uid).get()
    profile = profile_snap.to_dict() if profile_snap.exists else {}
    if existed:
        record_run(
            db,
            uid=user.uid,
            uni_id=(profile or {}).get("uniId") or user.uni_id,
            agent="Personal Assistant",
            trigger="assistant.key.delete",
            input_summary=f"Disconnected {slot} personal AI key",
            output_summary="The other key, if any, and lockedin platform AI remain in routing order",
            llm_source={},
        )
    return {**byok.public_status(db, user.uid), "deleted": existed}


def _own_conversation(db: Any, uid: str, conversation_id: str) -> tuple[Any, dict[str, Any]]:
    ref = db.collection(byok.CONVERSATIONS).document(conversation_id)
    snap = ref.get()
    doc = snap.to_dict() if snap.exists else None
    if not doc or doc.get("uid") != uid:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return ref, doc


def _public_conversation(conversation_id: str, doc: dict[str, Any], *, with_messages: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": conversation_id,
        "title": doc.get("title") or "Assistant chat",
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt"),
        "messageCount": len(doc.get("messages") or []),
    }
    if with_messages:
        out["messages"] = doc.get("messages") or []
    return out


@router.get("/conversations")
async def list_conversations(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """The student's own assistant conversations, newest first."""
    load_profile(db, user.uid)
    rows = [
        (snap.id, snap.to_dict() or {})
        for snap in db.collection(byok.CONVERSATIONS)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(50)
        .stream()
    ]
    rows.sort(key=lambda row: row[1].get("updatedAt") or "", reverse=True)
    return {
        "conversations": [
            _public_conversation(cid, doc, with_messages=False) for cid, doc in rows[:20]
        ],
        "suggestedPrompts": list(byok.SUGGESTED_PROMPTS),
    }


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """One own conversation with its messages. Other students get 404."""
    load_profile(db, user.uid)
    _, doc = _own_conversation(db, user.uid, conversation_id)
    return {"conversation": _public_conversation(conversation_id, doc, with_messages=True)}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Delete one own conversation and its history."""
    load_profile(db, user.uid)
    ref, _ = _own_conversation(db, user.uid, conversation_id)
    ref.delete()
    return {"deleted": True, "conversationId": conversation_id}


@router.delete("/conversations")
async def delete_all_conversations(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Delete every assistant conversation the student owns."""
    load_profile(db, user.uid)
    deleted = 0
    for snap in (
        db.collection(byok.CONVERSATIONS)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .limit(200)
        .stream()
    ):
        snap.reference.delete()
        deleted += 1
    return {"deleted": deleted}


def _student_context_lines(
    db: Any, profile: dict[str, Any]
) -> list[str]:
    """Courses, upcoming deadlines and weak topics for the prompt."""
    lines: list[str] = []
    courses = load_user_courses(db, profile)
    if courses:
        lines.append(
            "Enrolled courses: "
            + ", ".join(f"{c['code']} {c['title']}" for c in courses)
        )
    if profile.get("semester"):
        lines.append(f"Current semester: {profile['semester']}")
    today = tracker_service.today_iso()
    upcoming = [
        d
        for d in tracker_service.list_user_deadlines(db, profile)
        if d.get("status") == "confirmed" and str(d.get("dueAt") or "")[:10] >= today
    ][:8]
    if upcoming:
        lines.append("Upcoming confirmed deadlines:")
        for d in upcoming:
            lines.append(
                f"- {str(d.get('dueAt') or '')[:10]}: {d.get('courseId') or ''} "
                f"{d.get('title') or d.get('type') or 'Deadline'} ({d.get('type') or 'deadline'})"
            )
    else:
        lines.append("Upcoming confirmed deadlines: none in Calendar.")
    weak = list(profile.get("weakTopics") or [])[:12]
    lines.append(
        "Weak topics from quizzes: " + (", ".join(str(t) for t in weak) if weak else "none recorded yet.")
    )
    return lines


@router.post("/chat", dependencies=[Depends(enforce_llm_rate_limit)])
async def assistant_chat(
    req: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Chat with the Personal AI Assistant, grounded in the student's data."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Write a message first.")

    conversation_ref = None
    conversation: dict[str, Any] = {}
    if req.conversationId:
        conversation_ref, conversation = _own_conversation(db, user.uid, req.conversationId)
        if conversation.get("uniId") not in (None, uni_id):
            raise HTTPException(status_code=404, detail="Conversation not found.")
    history = [
        {"role": str(m.get("role") or "user"), "content": str(m.get("content") or "")}
        for m in (conversation.get("messages") or [])[-8:]
        if isinstance(m, dict)
    ]

    passages = await retrieval.retrieve_study_context(
        db,
        uid=user.uid,
        uni_id=uni_id,
        section_ids=_reconciled(db, profile, user.uid),
        course_id=req.courseId,
        query=message,
        limit=8,
        current_semester=profile.get("semester"),
        include_archive=req.includeArchive,
    )
    result = await personal_assistant.run(
        message=message,
        history=history,
        passages=passages,
        context_lines=_student_context_lines(db, profile),
        user_id=user.uid,
    )
    llm_source = peek_llm_source() or {"llmSource": "platform"}

    by_id: dict[str, dict[str, Any]] = {}
    for passage in passages:
        by_id.setdefault(passage["itemId"], passage)
    cited_ids = [iid for iid in result.usedItemIds if iid in by_id]
    cache: dict = {}
    sources = []
    for iid in cited_ids:
        passage = by_id[iid]
        source = {
            "itemId": iid,
            "title": passage["title"],
            "courseId": passage.get("courseId"),
            "week": passage.get("week"),
            "excerpt": passage["text"][:220],
            "visibility": passage.get("visibility", "private"),
            "sectionScope": passage.get("sectionScope"),
        }
        name = contributor_name_for(
            db,
            {"uid": passage.get("contributorUid"), "visibility": source["visibility"]},
            viewer_uid=user.uid,
            cache=cache,
        )
        if name:
            source["contributorName"] = name
        sources.append(source)

    now = utc_now()
    messages = list(conversation.get("messages") or [])
    messages.append({"role": "user", "content": message, "createdAt": now})
    messages.append(
        {
            "role": "assistant",
            "content": result.answer,
            "createdAt": now,
            "confidence": result.confidence,
            "sources": sources,
            "llmSource": llm_source.get("llmSource"),
            "llmProvider": llm_source.get("llmProvider"),
            "llmModel": llm_source.get("llmModel"),
        }
    )
    messages = messages[-MAX_STORED_MESSAGES:]
    if conversation_ref is None:
        conversation_ref = db.collection(byok.CONVERSATIONS).document()
        conversation = {
            "uid": user.uid,
            "uniId": uni_id,
            "title": message[:80],
            "createdAt": now,
        }
    conversation.update({"messages": messages, "updatedAt": now})
    conversation_ref.set(conversation)

    source_label = {
        "own_primary_key": "your primary key",
        "own_fallback_key": "your fallback key",
        "own_key": "your connected key",
        "platform_fallback": "lockedin fallback after your keys could not be used",
        "platform_privacy": "lockedin platform AI, used for privacy with other students' data",
        "platform": "lockedin platform AI",
    }.get(llm_source.get("llmSource"), "lockedin platform AI")
    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Personal Assistant",
        trigger="assistant.chat",
        input_summary=message,
        output_summary=(
            f"Answered ({result.confidence} confidence) with {len(sources)} source(s) "
            f"using {source_label}"
        ),
    )
    return {
        "conversationId": conversation_ref.id,
        "answer": result.answer,
        "confidence": result.confidence,
        "sources": sources,
        "suggestedFollowUps": result.suggestedFollowUps[:3],
        "llmSource": llm_source.get("llmSource"),
        "llmProvider": llm_source.get("llmProvider"),
        "llmModel": llm_source.get("llmModel"),
        "keyStatus": byok.public_status(db, user.uid),
    }
