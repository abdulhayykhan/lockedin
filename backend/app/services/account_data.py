"""Self-service data export, plus internal account deletion for manual requests.

Stated shared-contribution rule (also shown in Profile and the user
guide): private data is deleted; shared contributions are removed from
shared surfaces (shared vault items, section notes, feed posts and
comments, room and direct messages); records the section still needs for
integrity (deadlines, group tasks) stay but are anonymized so they no
longer name the student; moderation audit entries are retained in
anonymized form for safety. Privacy and Terms still need counsel review
before wider launch; that legal step is documented as a blocker in
docs/ADMIN-AND-SAFETY.md and is not claimed as done here.
"""

import logging
from typing import Any, Callable, Optional

from app.services import document_store as firestore
from app.services.document_store import FieldFilter

from app.agents.runs import utc_now
from app.services import file_blobs, safety, storage
from app.services.vault_store import CHUNKS, VAULT, delete_item_chunks, public_item

logger = logging.getLogger(__name__)

SHARED_CONTRIBUTION_RULE = (
    "Private data is deleted. Shared contributions (shared vault items, "
    "section notes, feed posts and comments, room and direct messages) are "
    "removed from shared surfaces. Deadlines and group tasks the section "
    "still needs stay, anonymized so they no longer name you. Moderation "
    "audit entries are kept anonymized for safety."
)

# Collections keyed by uid that belong entirely to the student.
_OWNED_COLLECTIONS = (
    "notifications",
    "quizzes",
    "quizAttempts",
    "examPlans",
    "agentRuns",
    "semesterRollovers",
    "semesterReports",
    "pushSubscriptions",
    "pushOutbox",
    "assistantConversations",
    "byokKeys",
    "pendingUploads",
    "uploadQuota",
    "ingestRetryQueue",
    "emailReminderMarkers",
    "conflictEmailMarkers",
)


def _docs(db: Any, collection: str, field: str, value: Any) -> list[dict[str, Any]]:
    return [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(collection)
        .where(filter=FieldFilter(field, "==", value))
        .stream()
    ]


_SECRET_KEYS = {
    "password", "codeHash", "salt", "keys", "endpoint", "ciphertext",
    "nonce", "encryptedKey", "apiKey", "token", "secret", "auth",
    "p256dh", "embedding", "storagePath", "privateKey", "refreshToken",
}


def _strip_secrets(data: Any) -> Any:
    """Recursively remove secret/internal fields at any depth."""
    if isinstance(data, dict):
        return {
            k: _strip_secrets(v) for k, v in data.items() if k not in _SECRET_KEYS
        }
    if isinstance(data, list):
        return [_strip_secrets(v) for v in data]
    return data


def export_account(db: Any, *, uid: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Everything lockedin holds about the student, as one JSON document."""
    vault_items = [public_item(i["id"], i) for i in _docs(db, VAULT, "uid", uid)]
    chunks = [
        {
            "itemId": c.get("itemId"),
            "index": c.get("index"),
            "text": c.get("text"),
            "courseId": c.get("courseId"),
            "week": c.get("week"),
            "semester": c.get("semester"),
        }
        for c in _docs(db, CHUNKS, "uid", uid)
    ]
    chunks.sort(key=lambda c: (str(c["itemId"]), c["index"] or 0))

    posts = _docs(db, "posts", "uid", uid)
    comments = []
    for post in [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("posts").limit(1000).stream()
    ]:
        for snap in (
            db.collection("posts")
            .document(post["id"])
            .collection("comments")
            .where(filter=FieldFilter("uid", "==", uid))
            .stream()
        ):
            comments.append({"postId": post["id"], "id": snap.id, **(snap.to_dict() or {})})

    threads = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("directThreads")
        .where(filter=FieldFilter("users", "array_contains", uid))
        .stream()
    ]
    messages = []
    for thread in threads:
        for snap in (
            db.collection("directThreads")
            .document(thread["id"])
            .collection("messages")
            .stream()
        ):
            data = snap.to_dict() or {}
            if data.get("uid") == uid:  # own messages only, not the other side's
                messages.append({"threadId": thread["id"], "id": snap.id, **data})

    room_messages = []
    for room in [s for s in db.collection("rooms").stream()]:
        for snap in (
            room.reference.collection("messages")
            .where(filter=FieldFilter("uid", "==", uid))
            .stream()
        ):
            room_messages.append(
                {"roomId": room.id, "id": snap.id, **(snap.to_dict() or {})}
            )

    connections = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("connections")
        .where(filter=FieldFilter("users", "array_contains", uid))
        .stream()
    ]
    groups = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    ]
    from app.agents.section_sync import user_cohorts

    cohorts = user_cohorts(profile)
    deadlines = [
        d
        for d in _docs(db, "deadlines", "uniId", profile.get("uniId"))
        if d.get("sectionId") in (profile.get("sectionIds") or [])
        or d.get("sectionId") in (profile.get("archivedSectionIds") or [])
        or d.get("createdBy") == uid
        or (d.get("audienceType") == "whole_section" and d.get("cohortId") in cohorts)
    ]
    group_tasks = []
    for group in groups:
        for snap in (
            db.collection("groups").document(group["id"]).collection("tasks").limit(200).stream()
        ):
            group_tasks.append(
                {"groupId": group["id"], "id": snap.id, **(snap.to_dict() or {})}
            )
    pending_group_invites = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("groups")
        .where(filter=FieldFilter("pendingInvites", "array_contains", uid))
        .limit(100)
        .stream()
    ]
    plan_snap = db.collection("plans").document(uid).get()
    cr_claims_mine = _docs(db, "crClaims", "claimantUid", uid)
    communities = [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection("communities")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .limit(50)
        .stream()
    ]

    byok_doc = {}
    snap = db.collection("byokKeys").document(uid).get()
    if snap.exists:
        raw_byok = snap.to_dict() or {}
        # Provider, model and last four only. The encrypted key itself is
        # never exported.
        fallback = raw_byok.get("fallback") if isinstance(raw_byok.get("fallback"), dict) else {}
        byok_doc = {
            "provider": raw_byok.get("provider"),
            "model": raw_byok.get("model"),
            "last4": raw_byok.get("last4"),
            "status": raw_byok.get("status"),
            "connectedAt": raw_byok.get("createdAt"),
            "fallback": {
                "provider": fallback.get("provider"),
                "model": fallback.get("model"),
                "last4": fallback.get("last4"),
                "status": fallback.get("status"),
                "connectedAt": fallback.get("createdAt"),
            } if fallback.get("ciphertext") else None,
        }

    return _strip_secrets({
        "exportedAt": utc_now(),
        "format": "lockedin-account-export/v1",
        "profile": dict(profile),
        "vaultItems": vault_items,
        "vaultExtractedText": chunks,
        "deadlines": deadlines,
        "groups": groups,
        "sectionNotes": _docs(db, "notesHub", "uid", uid),
        "feedPosts": posts,
        "feedComments": comments,
        "roomMessages": room_messages,
        "directMessages": messages,
        "connections": connections,
        "blocks": _docs(db, safety.BLOCKS, "blockerUid", uid),
        "reportsMade": _docs(db, safety.REPORTS, "reporterUid", uid),
        "notifications": _docs(db, "notifications", "uid", uid),
        "quizzes": _docs(db, "quizzes", "uid", uid),
        "quizAttempts": _docs(db, "quizAttempts", "uid", uid),
        "examPlans": _docs(db, "examPlans", "uid", uid),
        "agentRuns": _docs(db, "agentRuns", "uid", uid),
        "semesterRollovers": _docs(db, "semesterRollovers", "uid", uid),
        "semesterReports": _docs(db, "semesterReports", "uid", uid),
        "assistantConversations": _docs(db, "assistantConversations", "uid", uid),
        "groupTasks": group_tasks,
        "pendingGroupInvites": pending_group_invites,
        "studyPlan": (plan_snap.to_dict() or {}) if plan_snap.exists else None,
        "crClaims": cr_claims_mine,
        "communities": communities,
        "pushSubscriptionCount": len(_docs(db, "pushSubscriptions", "uid", uid)),
        "personalAiKey": byok_doc,
        "notes": (
            "Uploaded files themselves stay downloadable from your Vault "
            "while your account exists; this export carries their metadata "
            "and extracted text. Push subscription keys, sign-in codes and "
            "your connected personal AI key are never exported."
        ),
    })


def _delete_owned(db: Any, collection: str, field: str, uid: str) -> int:
    count = 0
    for snap in (
        db.collection(collection)
        .where(filter=FieldFilter(field, "==", uid))
        .stream()
    ):
        snap.reference.delete()
        count += 1
    return count


def delete_account(
    db: Any,
    *,
    uid: str,
    profile: dict[str, Any],
    delete_auth_user: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Delete or anonymize everything under the stated rule. Idempotent."""
    uni_id = profile.get("uniId")
    summary: dict[str, Any] = {"sharedContributionRule": SHARED_CONTRIBUTION_RULE}
    failures: list[str] = []

    # Tombstone FIRST: from this moment the account cannot sign in,
    # onboard again, or write new data while deletion runs, and a
    # failure partway leaves a retryable tombstone instead of a
    # half-deleted live account that can resurrect itself.
    user_ref = db.collection("users").document(uid)
    user_ref.set(
        {
            "uid": uid,
            "uniId": uni_id,
            "email": profile.get("email"),
            "deleted": True,
            "onboarded": False,
            "deletedAt": utc_now(),
        },
        merge=False,
    )

    # Vault: every item (private and shared) plus chunks and blob refs.
    vault_deleted = 0
    for item in _docs(db, VAULT, "uid", uid):
        try:
            delete_item_chunks(db, uid, item["id"])
            file_blobs.release_blob(db, item.get("contentHash"), item.get("storagePath"), ref_id=item["id"])
        except Exception as exc:  # noqa: BLE001 - keep deleting, report honestly
            failures.append(f"vault file cleanup: {exc}")
        db.collection(VAULT).document(item["id"]).delete()
        vault_deleted += 1
    summary["vaultItemsDeleted"] = vault_deleted
    # Pending/extracted upload objects that never became vault items.
    for pending in _docs(db, "pendingUploads", "uid", uid):
        if pending.get("storagePath"):
            try:
                storage.delete_blob(pending["storagePath"])
            except Exception as exc:  # noqa: BLE001
                failures.append(f"pending upload cleanup: {exc}")
    _delete_owned(db, CHUNKS, "uid", uid)

    summary["sectionNotesDeleted"] = _delete_owned(db, "notesHub", "uid", uid)

    # Feed posts (with comments) and the student's comments elsewhere.
    posts_deleted = 0
    for post in _docs(db, "posts", "uid", uid):
        for snap in db.collection("posts").document(post["id"]).collection("comments").stream():
            snap.reference.delete()
        db.collection("posts").document(post["id"]).delete()
        posts_deleted += 1
    summary["feedPostsDeleted"] = posts_deleted
    comments_deleted = 0
    for snap in db.collection("posts").stream():
        for comment in (
            snap.reference.collection("comments")
            .where(filter=FieldFilter("uid", "==", uid))
            .stream()
        ):
            comment.reference.delete()
            comments_deleted += 1
    summary["feedCommentsDeleted"] = comments_deleted
    for snap in db.collection("posts").limit(1000).stream():
        data = snap.to_dict() or {}
        updates = {}
        if uid in (data.get("likes") or []):
            updates["likes"] = firestore.ArrayRemove([uid])
        if uid in (data.get("saves") or []):
            updates["saves"] = firestore.ArrayRemove([uid])
        if updates:
            snap.reference.update(updates)
    for snap in db.collection("notesHub").limit(1000).stream():
        data = snap.to_dict() or {}
        if uid in (data.get("upvotes") or []):
            snap.reference.update({"upvotes": firestore.ArrayRemove([uid])})

    # Room messages deleted; room membership removed.
    room_messages_deleted = 0
    for snap in db.collection("rooms").stream():
        data = snap.to_dict() or {}
        for message in (
            snap.reference.collection("messages")
            .where(filter=FieldFilter("uid", "==", uid))
            .stream()
        ):
            message.reference.delete()
            room_messages_deleted += 1
        room_updates: dict[str, Any] = {}
        if uid in (data.get("members") or []):
            room_updates["members"] = firestore.ArrayRemove([uid])
        if data.get("createdBy") == uid:
            room_updates["createdBy"] = None
            room_updates["createdByName"] = "Former student"
        if room_updates:
            snap.reference.update(room_updates)
    summary["roomMessagesDeleted"] = room_messages_deleted

    # Direct messages deleted; threads removed.
    dm_deleted = 0
    for snap in (
        db.collection("directThreads")
        .where(filter=FieldFilter("users", "array_contains", uid))
        .stream()
    ):
        for message in snap.reference.collection("messages").stream():
            message.reference.delete()
            dm_deleted += 1
        snap.reference.delete()
    summary["directMessagesDeleted"] = dm_deleted

    # Deadlines stay for section integrity, anonymized.
    for deadline in _docs(db, "deadlines", "uniId", uni_id):
        updates: dict[str, Any] = {}
        if deadline.get("createdBy") == uid:
            updates["createdBy"] = None
            updates["createdByName"] = "Former student"
            updates["sourceText"] = ""
        if deadline.get("resolvedBy") == uid:
            updates["resolvedBy"] = None
        if uid in (deadline.get("confirmations") or []):
            updates["confirmations"] = [
                c for c in deadline["confirmations"] if c != uid
            ]
        if updates:
            db.collection("deadlines").document(deadline["id"]).update(updates)

    # Groups: membership removed, tasks anonymized, invites revoked.
    group_snaps = list(
        db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    ) + list(
        db.collection("groups")
        .where(filter=FieldFilter("pendingInvites", "array_contains", uid))
        .stream()
    )
    seen_groups: set[str] = set()
    for snap in group_snaps:
        if snap.id in seen_groups:
            continue
        seen_groups.add(snap.id)
        data = snap.to_dict() or {}
        updates: dict[str, Any] = {
            "members": firestore.ArrayRemove([uid]),
            "pendingInvites": firestore.ArrayRemove([uid]),
            "archivedMemberUids": firestore.ArrayRemove([uid]),
        }
        if data.get("createdBy") == uid:
            updates["createdBy"] = None
            updates["createdByName"] = "Former student"
        snap.reference.update(updates)
        for task in snap.reference.collection("tasks").stream():
            data = task.to_dict() or {}
            if data.get("ownerUid") == uid:
                task.reference.update(
                    {"ownerUid": None, "ownerName": "Former student"}
                )
    for snap in (
        db.collection("groupInviteLinks")
        .where(filter=FieldFilter("createdBy", "==", uid))
        .stream()
    ):
        snap.reference.update({"revoked": True})

    # Sections and community: membership removed, CR cleared if held.
    if uni_id:
        for snap in (
            db.collection("universities")
            .document(uni_id)
            .collection("sections")
            .stream()
        ):
            data = snap.to_dict() or {}
            updates = {}
            if uid in (data.get("members") or []):
                updates["members"] = firestore.ArrayRemove([uid])
            if uid in (data.get("archivedMemberUids") or []):
                updates["archivedMemberUids"] = firestore.ArrayRemove([uid])
            if data.get("crUid") == uid:
                updates["crUid"] = None
            if updates:
                snap.reference.update(updates)
    for snap in (
        db.collection("communities")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    ):
        snap.reference.update({"members": firestore.ArrayRemove([uid])})

    # Social graph and safety records.
    for snap in (
        db.collection("connections")
        .where(filter=FieldFilter("users", "array_contains", uid))
        .stream()
    ):
        snap.reference.delete()
    _delete_owned(db, safety.BLOCKS, "blockerUid", uid)
    _delete_owned(db, safety.BLOCKS, "blockedUid", uid)
    for snap in (
        db.collection(safety.REPORTS)
        .where(filter=FieldFilter("reporterUid", "==", uid))
        .stream()
    ):
        snap.reference.update({"reporterUid": None, "reporterName": "Former student"})
    for snap in (
        db.collection(safety.REPORTS)
        .where(filter=FieldFilter("reportedUid", "==", uid))
        .stream()
    ):
        snap.reference.update({"reportedUid": None, "reportedName": "Former student"})
    for snap in db.collection("crClaims").limit(1000).stream():
        data = snap.to_dict() or {}
        updates = {}
        if data.get("claimantUid") == uid:
            updates["claimantUid"] = None
            updates["claimantName"] = "Former student"
            if data.get("status") == "pending":
                updates["status"] = "withdrawn"
                updates["decidedAt"] = utc_now()
        if uid in (data.get("approvals") or []):
            updates["approvals"] = [a for a in data["approvals"] if a != uid]
        if updates:
            snap.reference.update(updates)
    # Audit entries stay for safety, anonymized.
    for snap in (
        db.collection(safety.AUDIT_LOG)
        .where(filter=FieldFilter("actorUid", "==", uid))
        .limit(500)
        .stream()
    ):
        snap.reference.update({"actorUid": None, "actorName": "Former student"})

    for collection in _OWNED_COLLECTIONS:
        _delete_owned(db, collection, "uid", uid)
    plan_ref = db.collection("plans").document(uid)
    if plan_ref.get().exists:
        plan_ref.delete()
    byok_ref = db.collection("byokKeys").document(uid)
    if byok_ref.get().exists:
        byok_ref.delete()

    safety.audit(
        db,
        actor_uid=uid,
        action="account.deleted",
        uni_id=uni_id,
        target_type="user",
        target_id=None,
        details={"vaultItemsDeleted": vault_deleted, "failures": failures},
    )
    auth_deleted = False
    if delete_auth_user is not None:
        try:
            delete_auth_user(uid)
            auth_deleted = True
        except Exception as exc:  # noqa: BLE001
            failures.append(f"auth user deletion: {exc}")
            logger.warning("Auth deletion failed for deleted account: %s", exc)
    if auth_deleted:
        user_ref.delete()
    summary["authUserDeleted"] = auth_deleted
    summary["failures"] = failures
    summary["deleted"] = True
    return summary
