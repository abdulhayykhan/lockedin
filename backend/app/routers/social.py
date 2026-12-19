"""Phase 6 Social routes: profile, connections, Study Buddy Match, feed, and study rooms."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import moderation, study_buddy_match
from app.agents.runs import record_run, utc_now
from app.auth import CurrentUser, get_current_user, get_db
from app.models.flow_c import RoomAgendaRequest
from app.models.social import (
    CommentRequest,
    ConnectionRequestPayload,
    CreatePostRequest,
    CreateRoomRequest,
    ProfileUpdateRequest,
    RoomMessageRequest,
)
from app.services import safety
from app.services.gemini import GeminiUnavailableError
from app.services.vault_store import load_profile
from app.rate_limit import enforce_llm_rate_limit, write_rate_limit

router = APIRouter(prefix="/api", tags=["social"])

CONNECTION_COOLDOWN_DAYS = 7
MAX_ROOM_MEMBERS = 200


def _public_room(room_id: str, room: dict[str, Any], viewer_uid: str) -> dict[str, Any]:
    """Room shape for clients: member count, never the member uid list."""
    members = room.get("members") or []
    return {
        "id": room_id,
        "name": room.get("name"),
        "topic": room.get("topic"),
        "description": room.get("description"),
        "agenda": room.get("agenda") or "",
        "summary": room.get("summary") or "",
        "archived": bool(room.get("archived")),
        "createdAt": room.get("createdAt"),
        "memberCount": len(members),
        "isMember": viewer_uid in members,
        "isCreator": room.get("createdBy") == viewer_uid,
    }


# Fields other students never see on a peer card.
PRIVATE_CARD_FIELDS = ("privacy",)


def _match_candidate(uid: str, d: dict[str, Any]) -> dict[str, Any]:
    """Public profile fields for peer cards and Study Buddy Match.

    Weak topics are private learning data: they are not included here,
    so neither classmates nor the match prompt (platform or BYOK) can
    ever receive another student's weak topics.
    """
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
        "projects": d.get("projects") or [],
        "badges": d.get("badges") or [],
        "reputation": d.get("reputation") or 0,
        "semesterHighlights": d.get("semesterHighlights"),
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


def _count_query(query: Any) -> int:
    """Count matches with a Firestore aggregation instead of streaming docs.

    Falls back to a capped stream for clients without aggregation support
    (including the test fakes), so profile stats never scan unboundedly.
    """
    count = getattr(query, "count", None)
    if callable(count):
        try:
            result = count().get()
            return int(result[0][0].value)
        except Exception:  # noqa: BLE001 - fall through to the capped stream
            pass
    return len(list(query.limit(1000).stream()))


@router.get("/social/profile")
async def get_my_profile(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Return the signed-in student's profile and contribution stats."""
    profile = load_profile(db, user.uid)
    vault_count = _count_query(
        db.collection("vaultItems").where(filter=FieldFilter("uid", "==", user.uid))
    )
    post_count = _count_query(
        db.collection("posts").where(filter=FieldFilter("uid", "==", user.uid))
    )
    return {"profile": profile, "stats": {"vaultItems": vault_count, "posts": post_count}}


@router.patch("/social/profile")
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
        # Only public text spends moderation (LLM) quota; privacy and
        # email-toggle edits are deterministic and never charged.
        await enforce_llm_rate_limit(user, db)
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
        updates["skills"] = list(dict.fromkeys(
            " ".join(s.split())[:60] for s in req.skills if s.strip()
        ))[:30]
    if req.interests is not None:
        updates["interests"] = list(dict.fromkeys(
            " ".join(i.split())[:60] for i in req.interests if i.strip()
        ))[:30]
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

    blocked = safety.blocked_uids(db, user.uid)
    for snap in all_users:
        if snap.id == user.uid or snap.id in blocked:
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
                    card.get("uniId") or "",
                    "duet dawood" if card.get("uniId") == "dawood-uet" else "",
                    " ".join(card["skills"]),
                    " ".join(card["courses"]),
                    " ".join(card["interests"]),
                ]
            ).lower()
            if search not in haystack:
                continue
        candidates.append(card)

    try:
        match_res = await study_buddy_match.run(profile, candidates[:50], user.uid)
        ranked = match_res.suggestions
    except GeminiUnavailableError:
        # AI unavailable (missing key, quota): fall back to shared-course
        # ranking so the People page still works instead of a 500.
        my_courses = set(profile.get("courseIds") or profile.get("courses") or [])
        ranked = []
        for c in candidates[:50]:
            shared = sorted(my_courses & set(c.get("courses") or []))
            ranked.append(
                type(
                    "FallbackSuggestion",
                    (),
                    {
                        "uid": c["uid"],
                        "reason": "Shares your courses" if shared else "From your university",
                        "sharedFocus": shared,
                        "score": 60 + 10 * len(shared),
                    },
                )()
            )
        ranked.sort(key=lambda s: -s.score)
    connection_state: dict[str, str] = {}
    for snap in db.collection("connections").stream():
        conn = snap.to_dict() or {}
        if user.uid not in (conn.get("fromUid"), conn.get("toUid")):
            continue
        other = conn.get("toUid") if conn.get("fromUid") == user.uid else conn.get("fromUid")
        status = str(conn.get("status") or "")
        if status == "pending":
            connection_state[other] = "pending_outgoing" if conn.get("fromUid") == user.uid else "pending_incoming"
        elif status == "accepted":
            connection_state[other] = "accepted"
    by_uid = {c["uid"]: _public_card(c) for c in candidates}
    suggestions = []
    for s in ranked:
        if s.uid in by_uid:
            suggestions.append(
                {
                    **by_uid[s.uid],
                    "reason": s.reason,
                    "sharedFocus": s.sharedFocus,
                    "score": s.score,
                    "connectionStatus": connection_state.get(s.uid, "none"),
                }
            )
    # Include remaining searchable peers if user explicitly searched
    if search and not suggestions:
        suggestions = [
            {**_public_card(c), "reason": "Matches your search", "sharedFocus": [], "score": 70,
             "connectionStatus": connection_state.get(c["uid"], "none")}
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


@router.post("/social/connections/request", dependencies=[Depends(write_rate_limit("connection-request", 60, 3600))])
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
    safety.assert_not_blocked(db, user.uid, req.targetUid)
    # Privacy: a private profile, or a university-only profile from
    # another university, cannot be connection-requested by uid guessing.
    target_vis = (target_data.get("privacy") or {}).get("profileVisibility", "public")
    if target_vis == "private" or (
        target_vis == "university" and target_data.get("uniId") != profile["uniId"]
    ):
        raise HTTPException(status_code=404, detail="Target student not found.")

    pair_id = "__".join(sorted([user.uid, req.targetUid]))
    conn_ref = db.collection("connections").document(pair_id)
    existing_snap = conn_ref.get()
    if existing_snap.exists:
        existing = existing_snap.to_dict() or {}
        if existing.get("status") in ("pending", "accepted"):
            return {"connection": existing}
        # Declined/withdrawn tombstone: cooldown before re-requesting,
        # so declining actually stops repeat requests.
        from datetime import datetime, timedelta, timezone

        decided_raw = str(existing.get("decidedAt") or existing.get("updatedAt") or "")
        try:
            decided = datetime.fromisoformat(decided_raw)
        except ValueError:
            decided = None
        if decided is not None and decided > datetime.now(timezone.utc) - timedelta(
            days=CONNECTION_COOLDOWN_DAYS
        ):
            raise HTTPException(
                status_code=429,
                detail="This connection was recently declined or withdrawn. Try again later.",
            )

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
    if not data or data.get("toUid") != user.uid or data.get("status") != "pending":
        raise HTTPException(status_code=404, detail="Connection request not found.")
    safety.assert_not_blocked(db, user.uid, data.get("fromUid"))
    now = utc_now()
    ref.update({"status": "accepted", "updatedAt": now})
    data["status"] = "accepted"
    data["updatedAt"] = now
    return {"connection": data}


@router.post("/social/connections/{conn_id}/decline")
async def decline_connection(
    conn_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Decline an incoming request (it disappears for both students)."""
    load_profile(db, user.uid)
    ref = db.collection("connections").document(conn_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("toUid") != user.uid or data.get("status") != "pending":
        raise HTTPException(status_code=404, detail="Connection request not found.")
    now = utc_now()
    ref.update({"status": "declined", "decidedAt": now, "updatedAt": now})
    return {"declined": True}


@router.post("/social/connections/{conn_id}/withdraw")
async def withdraw_connection(
    conn_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Withdraw an outgoing pending request."""
    load_profile(db, user.uid)
    ref = db.collection("connections").document(conn_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("fromUid") != user.uid or data.get("status") != "pending":
        raise HTTPException(status_code=404, detail="Connection request not found.")
    now = utc_now()
    ref.update({"status": "withdrawn", "decidedAt": now, "updatedAt": now})
    return {"withdrawn": True}


@router.post("/social/connections/{conn_id}/remove")
async def remove_connection(
    conn_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Remove an accepted connection; direct messaging ends with it."""
    load_profile(db, user.uid)
    ref = db.collection("connections").document(conn_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or user.uid not in (data.get("users") or []) or data.get("status") != "accepted":
        raise HTTPException(status_code=404, detail="Connection not found.")
    now = utc_now()
    ref.update({"status": "removed", "decidedAt": now, "updatedAt": now})
    return {"removed": True}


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
        .limit(200)
        .stream()
    )
    blocked = safety.blocked_uids(db, user.uid)
    items = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in snaps
        if (s.to_dict() or {}).get("status") in ("pending", "accepted")
        and not any(u in blocked for u in ((s.to_dict() or {}).get("users") or []))
    ]
    return {"connections": items}


# Moderation charges its own budget only when the LLM runs; clean
# posts from established senders pass the deterministic prefilter.
@router.post("/social/posts", dependencies=[Depends(write_rate_limit("post-create", 60, 3600))])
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
    view: str = Query(default="all", pattern="^(all|saved)$"),
    order: str = Query(default="newest", pattern="^(newest|top)$"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """List visible posts. Ordering is stated, never a hidden ranking."""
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

    blocked = safety.blocked_uids(db, user.uid)
    pairs = [
        pair
        for pair in visible_snaps.values()
        if pair[1].get("uid") not in blocked
        and (view != "saved" or user.uid in (pair[1].get("saves") or []))
    ]
    if order == "top":
        pairs.sort(
            key=lambda pair: (
                len(pair[1].get("likes") or []) + len(pair[1].get("saves") or []),
                pair[1].get("createdAt") or "",
            ),
            reverse=True,
        )
        ordering = "Most liked and saved first, then newest. No hidden ranking."
    else:
        pairs.sort(key=lambda pair: pair[1].get("createdAt") or "", reverse=True)
        ordering = "Newest first. No hidden ranking."
    posts = []
    for snap, d in pairs[:50]:
        comments = [
            {"id": c.id, **(c.to_dict() or {})}
            for c in snap.reference.collection("comments").limit(50).stream()
            if (c.to_dict() or {}).get("uid") not in blocked
        ]
        posts.append({"id": snap.id, **d, "comments": comments})
    return {"posts": posts, "view": view, "order": order, "ordering": ordering}


@router.post("/social/posts/{post_id}/like", dependencies=[Depends(write_rate_limit("post-like", 240, 3600))])
async def toggle_post_like(
    post_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    safety.assert_not_blocked(db, user.uid, data.get("uid"))
    likes = list(data.get("likes") or [])
    if user.uid in likes:
        ref.update({"likes": firestore.ArrayRemove([user.uid])})
        likes.remove(user.uid)
    else:
        ref.update({"likes": firestore.ArrayUnion([user.uid])})
        likes.append(user.uid)
    return {"id": post_id, "likes": likes}


@router.post("/social/posts/{post_id}/save", dependencies=[Depends(write_rate_limit("post-save", 240, 3600))])
async def toggle_post_save(
    post_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    safety.assert_not_blocked(db, user.uid, data.get("uid"))
    saves = list(data.get("saves") or [])
    if user.uid in saves:
        ref.update({"saves": firestore.ArrayRemove([user.uid])})
        saves.remove(user.uid)
    else:
        ref.update({"saves": firestore.ArrayUnion([user.uid])})
        saves.append(user.uid)
    return {"id": post_id, "saves": saves}


@router.post("/social/posts/{post_id}/comment", dependencies=[Depends(write_rate_limit("post-comment", 240, 3600))])
async def add_post_comment(
    post_id: str,
    req: CommentRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref, _, data = _load_visible_post(db, post_id, profile["uniId"])
    safety.assert_not_blocked(db, user.uid, data.get("uid"))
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


@router.delete("/social/posts/{post_id}")
async def delete_own_post(
    post_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = db.collection("posts").document(post_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != user.uid:
        raise HTTPException(status_code=404, detail="Post not found.")
    for comment in ref.collection("comments").limit(500).stream():
        comment.reference.delete()
    ref.delete()
    return {"deleted": True}


@router.delete("/social/posts/{post_id}/comments/{comment_id}")
async def delete_own_comment(
    post_id: str,
    comment_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = (
        db.collection("posts")
        .document(post_id)
        .collection("comments")
        .document(comment_id)
    )
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != user.uid:
        raise HTTPException(status_code=404, detail="Comment not found.")
    ref.delete()
    post_ref = db.collection("posts").document(post_id)
    if post_ref.get().exists:
        post_ref.update({"commentCount": firestore.Increment(-1)})
    return {"deleted": True}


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
    rooms = [
        _public_room(s.id, s.to_dict() or {}, user.uid)
        for s in room_snaps
        if not (s.to_dict() or {}).get("archived")
    ]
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
        "agenda": (getattr(req, "agenda", "") or "").strip(),
        "summary": "",
        "archived": False,
        "createdAt": utc_now(),
    }
    ref.set(room_doc)
    return {"room": _public_room(ref.id, room_doc, user.uid)}


@router.post("/social/rooms/{room_id}/join", dependencies=[Depends(write_rate_limit("room-join", 60, 3600))])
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
    if not data or data.get("archived"):
        raise HTTPException(status_code=404, detail="Study room not found.")
    safety.assert_not_blocked(db, user.uid, data.get("createdBy"))
    members = list(data.get("members") or [])
    if user.uid not in members and len(members) >= MAX_ROOM_MEMBERS:
        raise HTTPException(status_code=400, detail="This room is full.")
    ref.update({"members": firestore.ArrayUnion([user.uid])})
    if user.uid not in members:
        members.append(user.uid)
    data["members"] = members
    return {"room": _public_room(snap.id, data, user.uid)}


@router.get("/social/rooms/{room_id}/messages")
async def list_room_messages(
    room_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    room_snap = ref.get()
    room = room_snap.to_dict() if room_snap.exists else None
    if not room:
        raise HTTPException(status_code=404, detail="Study room not found.")
    if user.uid not in (room.get("members") or []):
        raise HTTPException(status_code=403, detail="Join the room to read its chat.")
    blocked = safety.blocked_uids(db, user.uid)
    msg_snaps = (
        ref.collection("messages")
        .order_by("createdAt", direction=firestore.Query.DESCENDING)
        .limit(100)
        .stream()
    )
    msgs = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in msg_snaps
        if (s.to_dict() or {}).get("uid") not in blocked
    ]
    msgs.sort(key=lambda m: m.get("createdAt") or "")
    return {
        "messages": msgs,
        "room": _public_room(room_id, room, user.uid),
        "refresh": "Messages load when you open or refresh the room; there is no live push in rooms yet.",
    }


@router.post("/social/rooms/{room_id}/messages", dependencies=[Depends(write_rate_limit("room-message", 240, 600))])
async def post_room_message(
    room_id: str,
    req: RoomMessageRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    snap = ref.get()
    room = snap.to_dict() if snap.exists else None
    if not room or room.get("archived"):
        raise HTTPException(status_code=404, detail="Study room not found.")
    # No auto-join: posting requires membership, so a blocked or
    # non-member student cannot insert themselves by posting.
    if user.uid not in (room.get("members") or []):
        raise HTTPException(status_code=403, detail="Join the room before posting.")
    safety.assert_not_blocked(db, user.uid, room.get("createdBy"))
    await moderation.enforce_moderation(
        db,
        uid=user.uid,
        uni_id=profile["uniId"],
        text=req.text,
        context="room.message",
        trigger="social.room_message",
        item_id=room_id,
    )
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


@router.post("/social/rooms/{room_id}/leave")
async def leave_room(
    room_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    if not ref.get().exists:
        raise HTTPException(status_code=404, detail="Study room not found.")
    ref.update({"members": firestore.ArrayRemove([user.uid])})
    return {"left": True}


@router.delete("/social/rooms/{room_id}/messages/{message_id}")
async def delete_own_room_message(
    room_id: str,
    message_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id).collection("messages").document(message_id)
    snap = ref.get()
    data = snap.to_dict() if snap.exists else None
    if not data or data.get("uid") != user.uid:
        raise HTTPException(status_code=404, detail="Message not found.")
    ref.delete()
    return {"deleted": True}


@router.patch("/social/rooms/{room_id}/agenda")
async def update_room_agenda(
    room_id: str,
    req: RoomAgendaRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Room creator sets the agenda and, after the session, the summary."""
    profile = load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    snap = ref.get()
    room = snap.to_dict() if snap.exists else None
    if not room:
        raise HTTPException(status_code=404, detail="Study room not found.")
    if room.get("createdBy") != user.uid:
        raise HTTPException(status_code=403, detail="Only the room creator can set the agenda.")
    text = "\n".join(p for p in (req.agenda, req.summary or "") if p.strip())
    if text.strip():
        await enforce_llm_rate_limit(user, db)
        await moderation.enforce_moderation(
            db,
            uid=user.uid,
            uni_id=profile["uniId"],
            text=text,
            context="room.agenda",
            trigger="social.room_agenda",
            item_id=room_id,
        )
    updates: dict[str, Any] = {"agenda": req.agenda.strip(), "updatedAt": utc_now()}
    if req.summary is not None:
        updates["summary"] = req.summary.strip()
    ref.update(updates)
    room.update(updates)
    return {"room": _public_room(room_id, room, user.uid)}


@router.post("/social/rooms/{room_id}/summary")
async def room_summary(
    room_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Deterministic session summary: agenda, participation, top terms."""
    load_profile(db, user.uid)
    ref = db.collection("rooms").document(room_id)
    snap = ref.get()
    room = snap.to_dict() if snap.exists else None
    if not room or user.uid not in (room.get("members") or []):
        raise HTTPException(status_code=404, detail="Study room not found.")
    messages = [
        s.to_dict() or {}
        for s in ref.collection("messages").limit(500).stream()
        if (s.to_dict() or {}).get("uid") not in safety.blocked_uids(db, user.uid)
    ]
    participants = sorted({m.get("authorName") or "Student" for m in messages})
    import re
    from collections import Counter

    words = Counter()
    for message in messages:
        for word in re.split(r"\W+", (message.get("text") or "").lower()):
            if len(word) >= 4:
                words[word] += 1
    summary = {
        "agenda": room.get("agenda") or "",
        "creatorSummary": room.get("summary") or "",
        "messageCount": len(messages),
        "participants": participants,
        "topTerms": [word for word, _ in words.most_common(8)],
        "generatedAt": utc_now(),
    }
    return {"summary": summary}
