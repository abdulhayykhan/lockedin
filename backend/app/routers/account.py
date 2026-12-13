"""Password, rollover, semester report, export/deletion, vault search."""

import hashlib
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from firebase_admin import auth as fb_auth
from google.cloud.firestore_v1.base_query import FieldFilter

from app.agents import moderation
from app.agents.runs import utc_now
from app.auth import CurrentUser, get_current_user, get_db, init_firebase
from app.models.flow_c import (
    DeleteAccountRequest,
    PasswordChangeRequest,
    RolloverRequest,
    SemesterReportRequest,
    SemesterReportUpdate,
    SnoozeRequest,
)
from app.rate_limit import check_rate_limit, enforce_llm_rate_limit
from app.services import account_data, rollover as rollover_service, safety
from app.services.user_flow import accessible_vault_items, with_contributor_names
from app.services.vault_store import VAULT, get_owned_item, load_profile, public_item

router = APIRouter(prefix="/api", tags=["account"])

RECENT_SIGN_IN_SECONDS = 600


def _require_recent_sign_in(user: CurrentUser) -> None:
    # Fail closed: a token without auth_time cannot prove recency.
    if not user.auth_time or time.time() - user.auth_time > RECENT_SIGN_IN_SECONDS:
        raise HTTPException(
            status_code=401,
            detail=(
                "For your safety, sign in again with a 6-digit code, then "
                "retry within 10 minutes."
            ),
        )


# ------------------------------------------------------------------ password


@router.get("/auth/password/status")
async def password_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    has_password: Optional[bool] = None
    try:
        init_firebase()
        record = fb_auth.get_user(user.uid)
        has_password = any(
            provider.provider_id == "password"
            for provider in (record.provider_data or [])
        )
    except Exception:  # noqa: BLE001 - status is advisory; change still works
        has_password = None
    return {
        "hasPassword": has_password,
        "rule": "At least 8 characters. A 6-digit code always works as recovery.",
    }


@router.post("/auth/password")
async def set_or_change_password(
    req: PasswordChangeRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Set or change the sign-in password from Profile (recent sign-in)."""
    profile = load_profile(db, user.uid)
    _require_recent_sign_in(user)
    if check_rate_limit(f"password:{user.uid}", 5, 3600) is not None:
        raise HTTPException(status_code=429, detail="Too many password changes. Try again later.")
    try:
        init_firebase()
        fb_auth.update_user(user.uid, password=req.newPassword)
        # Revoke refresh tokens so other sessions must sign in again with
        # the new password (or a fresh code); check_revoked then rejects
        # their outstanding ID tokens too.
        fb_auth.revoke_refresh_tokens(user.uid)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail="Could not update your password right now. Try again shortly.",
        ) from exc
    safety.audit(
        db,
        actor_uid=user.uid,
        action="account.password_changed",
        uni_id=profile["uniId"],
        target_type="user",
        target_id=user.uid,
    )
    return {"passwordSet": True}


# ------------------------------------------------------------------ rollover


@router.get("/rollover/status")
async def rollover_status(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    latest = rollover_service.latest_rollover(db, user.uid)
    snoozed_until = profile.get("rolloverSnoozedUntil")
    snoozed = bool(snoozed_until and snoozed_until > utc_now())
    started = profile.get("semesterStartedAt")
    stale = False
    if started:
        try:
            stale = datetime.fromisoformat(started) < datetime.now(timezone.utc) - timedelta(days=150)
        except ValueError:
            stale = False
    return {
        "semester": profile.get("semester"),
        "sectionName": profile.get("sectionName"),
        "archivedTerms": profile.get("archivedTerms") or [],
        "archivedSectionIds": profile.get("archivedSectionIds") or [],
        "snoozed": snoozed,
        "snoozedUntil": snoozed_until,
        "promptSuggested": stale and not snoozed,
        "promptReason": (
            "Your semester on file started over five months ago. Has the new semester started?"
            if stale
            else None
        ),
        "canUndo": bool(latest and (latest.get("undoUntil") or "") > utc_now()),
        "undoUntil": latest.get("undoUntil") if latest else None,
    }


@router.post("/rollover/preview")
async def rollover_preview(
    req: RolloverRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    course_ids = list(req.courseIds) + [c.code.upper() for c in req.customCourses]
    return rollover_service.preview_rollover(
        db,
        uid=user.uid,
        profile=profile,
        semester=req.semester,
        section_name=req.sectionName,
        course_ids=course_ids,
        custom_codes={c.code.strip().upper() for c in req.customCourses},
    )


@router.post("/rollover/confirm")
async def rollover_confirm(
    req: RolloverRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    if not req.confirm:
        raise HTTPException(
            status_code=400,
            detail="Review the preview and confirm to start the new semester.",
        )
    return rollover_service.confirm_rollover(
        db,
        uid=user.uid,
        profile=profile,
        semester=req.semester,
        section_name=req.sectionName,
        course_ids=req.courseIds,
        custom_courses=[c.model_dump() for c in req.customCourses],
        conflict_handovers=req.conflictHandovers,
    )


@router.post("/rollover/undo")
async def rollover_undo(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    return rollover_service.undo_rollover(db, uid=user.uid, profile=profile)


@router.post("/rollover/snooze")
async def rollover_snooze(
    req: SnoozeRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    until = (datetime.now(timezone.utc) + timedelta(days=req.days)).isoformat()
    db.collection("users").document(user.uid).update(
        {"rolloverSnoozedUntil": until, "updatedAt": utc_now()}
    )
    return {"snoozedUntil": until}


@router.get("/rollover/past-deadlines")
async def past_deadlines(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Archived-term deadlines with their confirmed/conflict outcome intact."""
    profile = load_profile(db, user.uid)
    archived = set(profile.get("archivedSectionIds") or [])
    items = []
    for snap in (
        db.collection("deadlines")
        .where(filter=FieldFilter("uniId", "==", profile["uniId"]))
        .stream()
    ):
        data = snap.to_dict() or {}
        if data.get("sectionId") in archived:
            items.append({"id": snap.id, **data})
    items.sort(key=lambda d: d.get("dueAt") or "")
    return {"deadlines": items}


# ------------------------------------------------------------ semester report


def _public_report(report: dict[str, Any]) -> dict[str, Any]:
    dismissed = set(report.get("dismissedSuggestions") or [])
    data = dict(report.get("data") or {})
    data["carryForwardSuggestions"] = [
        s for s in data.get("carryForwardSuggestions") or [] if s.get("id") not in dismissed
    ]
    return {
        "id": report.get("id"),
        "semester": report.get("semester"),
        "status": report.get("status"),
        "publishHighlights": bool(report.get("publishHighlights")),
        "visibility": report.get("visibility") or "private",
        "createdAt": report.get("createdAt"),
        "generatedAt": report.get("generatedAt"),
        "data": data if report.get("status") == "ready" else None,
    }


def _process_report(db: Any, report: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    data = rollover_service.build_semester_report(
        db, uid=report["uid"], profile=profile, semester=report["semester"]
    )
    updates = {"status": "ready", "data": data, "generatedAt": utc_now()}
    db.collection(rollover_service.REPORTS).document(report["id"]).update(updates)
    return {**report, **updates}


@router.post("/rollover/report")
async def request_semester_report(
    req: SemesterReportRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Queue a semester report. Queued and rate-aware; never blocks rollover."""
    profile = load_profile(db, user.uid)
    semester = req.semester or profile.get("semester")
    if not semester:
        raise HTTPException(status_code=400, detail="Choose a semester for the report.")
    if check_rate_limit(f"semester-report:{user.uid}", 3, 86400) is not None:
        raise HTTPException(
            status_code=429,
            detail="Semester reports are rate limited to protect shared quota. Try again tomorrow.",
        )
    existing = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(rollover_service.REPORTS)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .where(filter=FieldFilter("semester", "==", semester))
        .stream()
    ]
    if existing:
        report = sorted(existing, key=lambda r: r.get("createdAt") or "", reverse=True)[0]
        return {"report": _public_report(report), "alreadyQueued": True}
    ref = db.collection(rollover_service.REPORTS).document()
    report = {
        "id": ref.id,
        "uid": user.uid,
        "uniId": profile["uniId"],
        "semester": semester,
        "status": "queued",
        "publishHighlights": req.publishHighlights,
        "visibility": req.visibility if req.publishHighlights else "private",
        "dismissedSuggestions": [],
        "createdAt": utc_now(),
    }
    ref.set(report)
    return {"report": _public_report(report), "alreadyQueued": False}


@router.get("/rollover/report")
async def get_semester_report(
    semester: Optional[int] = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    reports = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(rollover_service.REPORTS)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .stream()
        if semester is None or (s.to_dict() or {}).get("semester") == semester
    ]
    if not reports:
        return {"report": None}
    report = sorted(reports, key=lambda r: r.get("createdAt") or "", reverse=True)[0]
    if report.get("status") == "queued":
        # Lazy worker: generation is deterministic and cheap, so a queued
        # report completes on first read instead of waiting for a scheduler.
        report = _process_report(db, report, profile)
    return {"report": _public_report(report)}


@router.patch("/rollover/report/{report_id}")
async def update_semester_report(
    report_id: str,
    req: SemesterReportUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    ref = db.collection(rollover_service.REPORTS).document(report_id)
    snap = ref.get()
    report = snap.to_dict() if snap.exists else None
    if not report or report.get("uid") != user.uid:
        raise HTTPException(status_code=404, detail="Semester report not found.")
    updates: dict[str, Any] = {"updatedAt": utc_now()}
    if req.publishHighlights is not None:
        updates["publishHighlights"] = req.publishHighlights
        if not req.publishHighlights:
            updates["visibility"] = "private"
    if req.visibility is not None:
        updates["visibility"] = req.visibility
        if req.visibility != "private":
            updates["publishHighlights"] = True
    if req.dismissSuggestionId:
        dismissed = list(dict.fromkeys([*(report.get("dismissedSuggestions") or []), req.dismissSuggestionId]))
        updates["dismissedSuggestions"] = dismissed
    ref.update(updates)
    report.update(updates)
    # Published highlights are denormalized onto the profile only on opt-in.
    if report.get("status") == "ready":
        data = report.get("data") or {}
        highlights = None
        if report.get("publishHighlights") and report.get("visibility") != "private":
            highlights = {
                "semester": report.get("semester"),
                "visibility": report.get("visibility"),
                "materialContributed": data.get("materialContributed"),
                "upvotesEarned": data.get("upvotesEarned"),
                "deadlinesConfirmed": data.get("deadlinesConfirmed"),
            }
        db.collection("users").document(user.uid).update(
            {"semesterHighlights": highlights, "updatedAt": utc_now()}
        )
    return {"report": _public_report({"id": report_id, **report})}


def process_queued_reports(db: Any, *, limit: int = 20) -> dict[str, Any]:
    """Scheduler batch for queued semester reports (rate-aware cap)."""
    queued = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(rollover_service.REPORTS)
        .where(filter=FieldFilter("status", "==", "queued"))
        .limit(limit)
        .stream()
    ]
    processed = 0
    for report in queued:
        snap = db.collection("users").document(report["uid"]).get()
        profile = snap.to_dict() if snap.exists else None
        if not profile:
            continue
        _process_report(db, report, profile)
        processed += 1
    return {"processed": processed}


# ------------------------------------------------------------- export/delete


@router.get("/account/export")
async def export_my_data(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = load_profile(db, user.uid)
    if check_rate_limit(f"export:{user.uid}", 5, 3600) is not None:
        raise HTTPException(status_code=429, detail="Too many exports. Try again later.")
    return account_data.export_account(db, uid=user.uid, profile=profile)


@router.post("/account/delete")
async def delete_my_account(
    req: DeleteAccountRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    try:
        profile = load_profile(db, user.uid)
    except HTTPException:
        # Retry path: a previous deletion left a tombstone (auth user
        # may still exist). Allow finishing it instead of stranding it.
        snap = db.collection("users").document(user.uid).get()
        tombstone = snap.to_dict() if snap.exists else None
        if not tombstone or not tombstone.get("deleted"):
            raise
        profile = tombstone
    _require_recent_sign_in(user)
    if req.confirm.strip() != "DELETE":
        raise HTTPException(status_code=400, detail='Type DELETE to confirm account deletion.')
    if req.email.strip().lower() != (user.email or "").strip().lower():
        raise HTTPException(status_code=400, detail="Enter your university email to confirm.")

    def _delete_auth(uid: str) -> None:
        init_firebase()
        fb_auth.delete_user(uid)

    return account_data.delete_account(
        db, uid=user.uid, profile=profile, delete_auth_user=_delete_auth
    )


@router.get("/account/deletion-rule")
async def deletion_rule(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    load_profile(db, user.uid)
    return {"sharedContributionRule": account_data.SHARED_CONTRIBUTION_RULE}


# --------------------------------------------------------------- vault search


def _normalized_title(title: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


@router.get("/vault/search")
async def search_vault(
    q: str = Query(default="", max_length=200),
    semester: Optional[int] = Query(default=None),
    course_id: Optional[str] = Query(default=None, alias="courseId"),
    include_archive: bool = Query(default=True, alias="includeArchive"),
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Cross-semester search over material the student may see.

    Duplicate versions (same content hash, same link, or same normalized
    title in a course) are grouped, newest first, with every contributor
    credited. Nothing outside the student's visibility rules can match.
    """
    profile = load_profile(db, user.uid)
    blocked = safety.blocked_uids(db, user.uid)
    items = accessible_vault_items(db, uid=user.uid, profile=profile, limit=1000)
    words = [w for w in re.split(r"\W+", q.lower()) if len(w) >= 2]
    results = []
    for item in items:
        if item.get("uid") != user.uid and item.get("uid") in blocked:
            continue
        if item.get("mergedInto"):
            continue
        if semester is not None and item.get("semester") != semester:
            continue
        if not include_archive and isinstance(item.get("semester"), int):
            if isinstance(profile.get("semester"), int) and item["semester"] < profile["semester"]:
                continue
        if course_id and item.get("courseId") != course_id:
            continue
        haystack = " ".join(
            [
                item.get("title") or "",
                item.get("summary") or "",
                " ".join(item.get("tags") or []),
                " ".join(item.get("keyPoints") or []),
                item.get("courseCode") or "",
                item.get("courseTitle") or "",
                item.get("url") or "",
                (item.get("text") or "")[:2000],
            ]
        ).lower()
        if words and not all(word in haystack for word in words):
            continue
        score = sum(haystack.count(word) for word in words)
        results.append((score, item))
    results.sort(
        key=lambda pair: (pair[0], pair[1].get("createdAt") or ""), reverse=True
    )
    public = with_contributor_names(
        db,
        [public_item(item["id"], item) for _, item in results[:100]],
        viewer_uid=user.uid,
    )
    by_id = {item["id"]: item for _, item in results}
    groups: dict[str, dict[str, Any]] = {}
    for entry in public:
        raw = by_id[entry["id"]]
        key = (
            raw.get("contentHash")
            or (raw.get("url") or "").strip().lower()
            or f"{raw.get('courseId')}:{_normalized_title(raw.get('title'))}"
        )
        # The grouping key can be a raw content hash; clients only ever
        # see an opaque digest of it, never the hash itself.
        opaque_key = hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:16]
        group = groups.setdefault(
            key,
            {
                "key": opaque_key,
                "primary": entry,
                "versions": [],
                "contributors": [],
            },
        )
        group["versions"].append(entry)
        contributor = entry.get("contributorName")
        if contributor and contributor not in group["contributors"]:
            group["contributors"].append(contributor)
    grouped = []
    for group in groups.values():
        group["versions"].sort(key=lambda v: v.get("createdAt") or "", reverse=True)
        group["primary"] = group["versions"][0]
        group["duplicateCount"] = len(group["versions"]) - 1
        grouped.append(group)
    return {
        "query": q,
        "results": public,
        "groups": grouped,
        "ordering": "Best match first, then newest. Duplicates are grouped with every contributor credited.",
    }


@router.post("/vault/items/{item_id}/merge-duplicates")
async def merge_duplicates(
    item_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Merge the owner's duplicate versions into one primary item.

    Duplicates are kept (non-destructive) but marked merged and unshared;
    tags are unioned and contributor credit stays on the primary. Other
    students' copies are never merged or touched.
    """
    profile = load_profile(db, user.uid)
    ref, primary = get_owned_item(db, user.uid, item_id)
    if primary.get("uniId") != profile["uniId"]:
        raise HTTPException(status_code=404, detail="Item not found.")
    own = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(VAULT)
        .where(filter=FieldFilter("uid", "==", user.uid))
        .stream()
    ]
    duplicates = []
    for item in own:
        if item["id"] == item_id or item.get("mergedInto"):
            continue
        same_hash = (
            primary.get("contentHash")
            and item.get("contentHash") == primary.get("contentHash")
        )
        same_url = (
            primary.get("url")
            and (item.get("url") or "").strip().lower()
            == primary["url"].strip().lower()
        )
        same_title = (
            item.get("courseId") == primary.get("courseId")
            and _normalized_title(item.get("title"))
            and _normalized_title(item.get("title"))
            == _normalized_title(primary.get("title"))
        )
        if same_hash or same_url or same_title:
            duplicates.append(item)
    tags = [
        " ".join(str(t).split())[:30]
        for t in (primary.get("tags") or [])
        if str(t).strip()
    ]
    new_tags: list[str] = []
    for duplicate in duplicates:
        for tag in duplicate.get("tags") or []:
            clean = " ".join(str(tag).split())[:30]
            if clean and clean not in tags and clean not in new_tags:
                new_tags.append(clean)
    # Tags merged onto an already-shared item become visible to
    # classmates, so new tags run Moderation first and fail closed.
    if new_tags and primary.get("visibility", "private") != "private":
        await enforce_llm_rate_limit(user)
        await moderation.enforce_moderation(
            db,
            uid=user.uid,
            uni_id=profile["uniId"],
            text=" ".join(new_tags),
            context=f"vault.merge_tags ({primary.get('visibility')})",
            trigger="vault.merge_duplicates",
            item_id=item_id,
        )
    tags = (tags + new_tags)[:12]
    for duplicate in duplicates:
        db.collection(VAULT).document(duplicate["id"]).update(
            {
                "mergedInto": item_id,
                "visibility": "private",
                "sectionId": None,
                "updatedAt": utc_now(),
            }
        )
    ref.update({"tags": tags, "updatedAt": utc_now()})
    primary["tags"] = tags
    return {
        "item": public_item(item_id, primary),
        "mergedCount": len(duplicates),
        "mergedIds": [d["id"] for d in duplicates],
    }


@router.post(
    "/vault/items/{item_id}/curate-link",
    dependencies=[Depends(enforce_llm_rate_limit)],
)
async def curate_link(
    item_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Retry link curation for an existing reference-only link item."""
    from app.agents import orchestrator

    profile = load_profile(db, user.uid)
    ref, data = get_owned_item(db, user.uid, item_id)
    if data.get("kind") != "link" or not data.get("url"):
        raise HTTPException(status_code=400, detail="Only link items can be curated.")
    result = await orchestrator.curate_existing_link(db, user, profile, ref, data)
    return {"item": result}
