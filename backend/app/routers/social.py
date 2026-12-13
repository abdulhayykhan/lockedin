"""Phase 6 Social routes: profile, connections, Study Buddy Match, feed, and study rooms."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import moderation, study_buddy_match
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.social import (
    CommentRequest,
    ConnectionRequestPayload,
    CreatePostRequest,
    CreateRoomRequest,
    ProfileUpdateRequest,
    RoomMessageRequest,
)
from app.services.vault_store import load_profile
from app.rate_limit import enforce_llm_rate_limit

router = APIRouter(prefix="/api", tags=["social"])


# Fields Study Buddy Match may read but other students never see.
PRIVATE_CARD_FIELDS = ("weakTopics", "privacy")


def _match_candidate(uid: str, d: dict[str, Any]) -> dict[str, Any]:
    """Profile fields given to the Study Buddy Match agent (includes private signals)."""
    return {
        "uid": uid,
        "name": d.get("name") or "Student",
        "uniId": d.get("uniId"),
        "uniName": d.get("uniName"),
        "degree": d.get("degree"),
        "semester": d.get("semester"),
        "skills": d.get("skills") or [],
        "interests": d.get("interests") or [],
        "goals": d.get("goals") or "",
        "courses": d.get("courses") or [],
        "weakTopics": d.get("weakTopics") or [],
        "projects": d.get("projects") or [],
        "badges": d.get("badges") or [],
        "reputation": d.get("reputation") or 0,
        "privacy": d.get("privacy") or {"profileVisibility": "public"},
    }


def _public_card(candidate: dict[str, Any]) -> dict[str, Any]:
    """What another student sees: the candidate without private fields."""
    return {k: v for k, v in candidate.items() if k not in PRIVATE_CARD_FIELDS}


def _post_visible(post: dict[str, Any], uni_id: str) -> bool:
    """Public posts are cross-university; anything else stays inside the author's university."""
    return post.get("visibility", "public") == "public" or post.get("uniId") == uni_id


def _load_visible_post(db: Any, post_id: str, uni_id: str) -> tuple[Any, Any, dict[str, Any]]:
    ref = db.collection("posts").document(post_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or not _post_visible(data, uni_id):
        raise HTTPException(status_code=404, detail="Post not found.")
    return ref, snap, data


@router.get("/social/profile")
async def get_my_profile(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the signed-in student's profile and contribution stats."""
    profile = load_profile(db, user.uid)
    vault_count = len(
        list(db.collection("vaultItems").where(filter=FieldFilter("uid", "==", user.uid)).stream())
    )
    post_count = len(
        list(db.collection("posts").where(filter=FieldFilter("uid", "==", user.uid)).stream())
    )
    return {"profile": profile, "stats": {"vaultItems": vault_count, "posts": post_count}}


@router.patch("/social/profile", dependencies=[Depends(enforce_llm_rate_limit)])
async def update_my_profile(
    req: ProfileUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Update profile fields, projects, and privacy settings (public text runs Moderation first)."""
    profile = load_profile(db, user.uid)
    public_text = "\n".join(
        [
            req.name or "",
            " ".join(req.skills or []),
            " ".join(req.interests or []),
            req.goals or "",
            *(f"{p.title} {p.description} {p.link or ''}" for p in (req.projects or [])),
        ]
    ).strip()
    if public_text:
        await moderation.enforce_moderation(
            db,
            uid=user.uid,
            uni_id=profile["uniId"],
            text=public_text,
            context="profile.update",
            trigger="social.profile",
        )
    updates: dict[str, Any] = {"updatedAt": utc_now()}
    if req.name is not None:
        updates["name"] = req.name.strip()
    if req.skills is not None:
        updates["skills"] = [s.strip() for s in req.skills if s.strip()]
    if req.interests is not None:
        updates["interests"] = [i.strip() for i in req.interests if i.strip()]
    if req.goals is not None:
        updates["goals"] = req.goals.strip()
    if req.projects is not None:
        updates["projects"] = [p.model_dump() for p in req.projects]
    if req.privacy is not None:
        updates["privacy"] = req.privacy.model_dump()
    if req.emailDeadlineReminders is not None:
        updates["emailDeadlineReminders"] = req.emailDeadlineReminders
    if req.emailConflictAlerts is not None:
        updates["emailConflictAlerts"] = req.emailConflictAlerts

    db.collection("users").document(user.uid).update(updates)
    profile.update(updates)
    return {"profile": profile}


@router.get("/people/suggestions", dependencies=[Depends(enforce_llm_rate_limit)])
async def get_study_buddy_suggestions(
    q: Optional[str] = Query(default=None, max_length=100),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return cross-university Study Buddy Match suggestions (and optional keyword search)."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]

    own_snaps = list(
        db.collection("users")
        .where(filter=FieldFilter("onboarded", "==", True))
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .limit(100)
        .stream()
    )
    public_snaps = list(
        db.collection("users")
        .where(filter=FieldFilter("onboarded", "==", True))
        .limit(100)
        .stream()
    )
    seen_uids: dict[str, Any] = {}
    for snap in own_snaps + public_snaps:
        seen_uids[snap.id] = snap
    all_users = list(seen_uids.values())
    candidates: list[dict[str, Any]] = []
    search = (q or "").strip().lower()

    for snap in all_users:
        if snap.id == user.uid:
            continue
        d = snap.to_dict() or {}
        vis = (d.get("privacy") or {}).get("profileVisibility", "public")
        if vis == "private":
            continue
        if vis == "university" and d.get("uniId") != uni_id:
            continue
        card = _match_candidate(snap.id, d)
        if search:
            haystack = " ".join(
                [
                    card["name"],
                    card.get("uniName") or "",
                    " ".join(card["skills"]),
                    " ".join(card["courses"]),
                    " ".join(card["interests"]),
                ]
            ).lower()
            if search not in haystack:
                continue
        candidates.append(card)

    match_res = await study_buddy_match.run(profile, candidates, user.uid)
    by_uid = {c["uid"]: _public_card(c) for c in candidates}
    suggestions = []
    for s in match_res.suggestions:
        if s.uid in by_uid:
            suggestions.append(
                {
                    **by_uid[s.uid],
                    "reason": s.reason,
                    "sharedFocus": s.sharedFocus,
                    "score": s.score,
                }
            )
    # Include remaining searchable peers if user explicitly searched
    if search and not suggestions:
        suggestions = [
            {**_public_card(c), "reason": "Matches your search", "sharedFocus": [], "score": 70}
            for c in candidates[:10]
        ]

    record_run(
        db,
        uid=user.uid,
        uni_id=uni_id,
        agent="Study Buddy Match",
        trigger="people.suggestions",
        input_summary=f"{len(candidates)} visible peer(s); query={q or 'none'}",
        output_summary=f"Suggested {len(suggestions)} study buddy match(es)",
    )
    return {"suggestions": suggestions, "peers": [_public_card(c) for c in candidates[:20]]}


@router.post("/social/connections/request")
async def send_connection_request(
    req: ConnectionRequestPayload,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Send a connection request to another verified student."""
    profile = load_profile(db, user.uid)
    if req.targetUid == user.uid:
        raise HTTPException(status_code=400, detail="Cannot connect with yourself.")
    target_snap = db.collection("users").document(req.targetUid).get()
    target_data = target_snap.to_dict() if target_snap.exists else None
    if not target_data or not target_data.get("onboarded"):
        raise HTTPException(status_code=404, detail="Target student not found.")

    pair_id = "__".join(sorted([user.uid, req.targetUid]))
    conn_ref = db.collection("connections").document(pair_id)
    if conn_ref.get().exists:
        return {"connection": conn_ref.get().to_dict()}

    now = utc_now()
    conn_doc = {
        "id": pair_id,
        "users": [user.uid, req.targetUid],
        "fromUid": user.uid,
        "toUid": req.targetUid,
        "fromName": profile.get("name") or "Student",
        "toName": target_data.get("name", req.targetUid),
        "fromUni": profile.get("uniName"),
        "toUni": target_data.get("uniName"),
        "status": "pending",
        "createdAt": now,
        "updatedAt": now,
    }
    conn_ref.set(conn_doc)
    return {"connection": conn_doc}


@router.post("/social/connections/{conn_id}/accept")
async def accept_connection(
    conn_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Accept a pending connection request."""
    load_profile(db, user.uid)
    ref = db.collection("connections").document(conn_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("toUid") != user.uid:
        raise HTTPException(status_code=404, detail="Connection request not found.")
    now = utc_now()
    ref.update({"status": "accepted", "updatedAt": now})
    data["status"] = "accepted"
    data["updatedAt"] = now
    return {"connection": data}


@router.get("/social/connections")
async def list_connections(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List pending and accepted connections for the student."""
    load_profile(db, user.uid)
    snaps = (
        db.collection("connections")
        .where(filter=FieldFilter("users", "array_contains", user.uid))
        .stream()
    )
    items = [{"id": s.id, **(s.to_dict() or {})} for s in snaps]
    return {"connections": items}


@router.post("/social/posts", dependencies=[Depends(enforce_llm_rate_limit)])
async def create_post(
    req: CreatePostRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a feed post after Moderation safety check."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    mod = await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=uni_id,
        text=f"{req.title}\n{req.content}",
        context=f"feed.post ({req.visibility})",
        trigger="social.post",
    )
    now = utc_now()
    ref = db.collection("posts").document()
    post_doc = {
        "id": ref.id,
        "uid": user.uid,
        "authorName": profile.get("name") or "Student",
        "uniId": uni_id,
        "uniName": profile.get("uniName"),
        "kind": req.kind,
        "title": req.title.strip(),
        "content": req.content.strip(),
        "visibility": req.visibility,
        "tags": [t.strip() for t in req.tags if t.strip()],
        "moderationStatus": mod.decision,
        "likes": [],
        "saves": [],
        "commentCount": 0,
        "createdAt": now,
    }
    ref.set(post_doc)
    return {"post": post_doc}


@router.get("/social/posts")
async def list_posts(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List visible posts for the student's feed."""
    profile = load_profile(db, user.uid)
    uni_id = profile["uniId"]
    own_snaps = list(
        db.collection("posts")
        .where(filter=FieldFilter("uniId", "==", uni_id))
        .limit(60)
        .stream()
    )
    public_snaps = list(
        db.collection("posts")
        .where(filter=FieldFilter("visibility", "==", "public"))
        .limit(60)
        .stream()
    )
    visible_snaps: dict[str, tuple[Any, dict[str, Any]]] = {}
    for snap in own_snaps + public_snaps:
        if snap.id in visible_snaps:
            continue
        d = snap.to_dict() or {}
        if _post_visible(d, uni_id):
            visible_snaps[snap.id] = (snap, d)

    ordered = sorted(
        visible_snaps.values(),
        key=lambda pair: pair[1].get("createdAt") or "",
        reverse=True,
    )[:50]
    posts = []
    for snap, d in ordered:
        comments = [
            {"id": c.id, **(c.to_dict() or {})}
            for c in snap.reference.collection("comments").limit(50).stream()
        ]
        posts.append({"id": snap.id, **d, "comments": comments})
    return {"posts": posts}


@router.post("/social/posts/{post_id}/like")
async def toggle_post_like(
    post_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    likes = list(data.get("likes") or [])
    if user.uid in likes:
        likes.remove(user.uid)
    else:
        likes.append(user.uid)
    ref.update({"likes": likes})
    return {"id": post_id, "likes": likes}


@router.post("/social/posts/{post_id}/save")
async def toggle_post_save(
    post_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    saves = list(data.get("saves") or [])
    if user.uid in saves:
        saves.remove(user.uid)
    else:
        saves.append(user.uid)
    ref.update({"saves": saves})
    return {"id": post_id, "saves": saves}


@router.post("/social/posts/{post_id}/comment", dependencies=[Depends(enforce_llm_rate_limit)])
async def add_post_comment(
    post_id: str,
    req: CommentRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        text=req.text,
        context="feed.comment",
        trigger="social.comment",
        item_id=post_id,
    )
    c_ref = ref.collection("comments").document()
    c_doc = {
        "id": c_ref.id,
        "uid": user.uid,
        "authorName": profile.get("name") or "Student",
        "uniName": profile.get("uniName"),
        "text": req.text.strip(),
        "createdAt": utc_now(),
    }
    c_ref.set(c_doc)
    ref.update({"commentCount": firestore.Increment(1)})
    return {"comment": c_doc}


@router.get("/social/rooms")
async def list_rooms(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List cross-university topic study rooms."""
    load_profile(db, user.uid)
    room_snaps = (
        db.collection("rooms")
        .order_by("createdAt", direction=firestore.Query.DESCENDING)
        .limit(100)
        .stream()
    )
    rooms = [{"id": s.id, **(s.to_dict() or {})} for s in room_snaps]
    rooms.sort(key=lambda r: r.get("createdAt") or "", reverse=True)
    return {"rooms": rooms}


@router.post("/social/rooms", dependencies=[Depends(enforce_llm_rate_limit)])
async def create_room(
    req: CreateRoomRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Create a cross-university topic study room (Moderation checks its name and description)."""
    profile = load_profile(db, user.uid)
    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        text=f"{req.name}\n{req.topic}\n{req.description}",
        context="room.create",
        trigger="social.room",
    )
    ref = db.collection("rooms").document()
    room_doc = {
        "id": ref.id,
        "name": req.name.strip(),
        "topic": req.topic.strip(),
        "description": req.description.strip(),
        "createdBy": user.uid,
        "uniId": profile["uniId"],
        "members": [user.uid],
        "createdAt": utc_now(),
    }
    ref.set(room_doc)
    return {"room": room_doc}


@router.post("/social/rooms/{room_id}/join")
async def join_room(
    room_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Join a cross-university study room."""
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data:
        raise HTTPException(status_code=404, detail="Study room not found.")
    ref.update({"members": firestore.ArrayUnion([user.uid])})
    members = list(data.get("members") or [])
    if user.uid not in members:
        members.append(user.uid)
    data["members"] = members
    return {"room": {"id": snap.id, **data}}


@router.get("/social/rooms/{room_id}/messages")
async def list_room_messages(
    room_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    if not ref.get().exists:
        raise HTTPException(status_code=404, detail="Study room not found.")
    msg_snaps = (
        ref.collection("messages")
        .order_by("createdAt", direction=firestore.Query.DESCENDING)
        .limit(100)
        .stream()
    )
    msgs = [{"id": s.id, **(s.to_dict() or {})} for s in msg_snaps]
    msgs.sort(key=lambda m: m.get("createdAt") or "")
    return {"messages": msgs}


@router.post("/social/rooms/{room_id}/messages", dependencies=[Depends(enforce_llm_rate_limit)])
async def post_room_message(
    room_id: str,
    req: RoomMessageRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Study room not found.")
    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        text=req.text,
        context="room.message",
        trigger="social.room_message",
        item_id=room_id,
    )
    if user.uid not in ((snap.to_dict() or {}).get("members") or []):
        ref.update({"members": firestore.ArrayUnion([user.uid])})
    m_ref = ref.collection("messages").document()
    msg_doc = {
        "id": m_ref.id,
        "uid": user.uid,
        "authorName": profile.get("name") or "Student",
        "uniName": profile.get("uniName"),
        "text": req.text.strip(),
        "createdAt": utc_now(),
    }
    m_ref.set(msg_doc)
    return {"message": msg_doc}
