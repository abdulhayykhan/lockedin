"""Self-service data export and account deletion.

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

from firebase_admin import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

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
)


def _docs(db: Any, collection: str, field: str, value: Any) -> list[dict[str, Any]]:
    return [
        {"id": s.id, **(s.to_dict() or {})}
        for s in db.collection(collection)
        .where(filter=FieldFilter(field, "==", value))
        .stream()
    ]


def _strip_secrets(data: dict[str, Any]) -> dict[str, Any]:
    blocked = {"password", "codeHash", "salt", "keys", "endpoint"}
    return {k: v for k, v in data.items() if k not in blocked}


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
    for post in _docs(db, "posts", "uniId", profile.get("uniId")):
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
            messages.append(
                {"threadId": thread["id"], "id": snap.id, **(snap.to_dict() or {})}
            )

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
    deadlines = [
        d
        for d in _docs(db, "deadlines", "uniId", profile.get("uniId"))
        if d.get("sectionId") in (profile.get("sectionIds") or [])
        or d.get("sectionId") in (profile.get("archivedSectionIds") or [])
        or d.get("createdBy") == uid
    ]

    byok_doc = {}
    snap = db.collection("byokKeys").document(uid).get()
    if snap.exists:
        raw_byok = snap.to_dict() or {}
        # Provider, model and last four only. The encrypted key itself is
        # never exported.
        byok_doc = {
            "provider": raw_byok.get("provider"),
            "model": raw_byok.get("model"),
            "last4": raw_byok.get("last4"),
            "status": raw_byok.get("status"),
            "connectedAt": raw_byok.get("createdAt"),
        }

    return {
        "exportedAt": utc_now(),
        "format": "lockedin-account-export/v1",
        "profile": _strip_secrets(dict(profile)),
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
        "personalAiKey": byok_doc,
        "notes": (
            "Uploaded files themselves stay downloadable from your Vault "
            "while your account exists; this export carries their metadata "
            "and extracted text. Push subscription keys, sign-in codes and "
            "your connected personal AI key are never exported."
        ),
    }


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
        if uid in (data.get("members") or []):
            snap.reference.update({"members": firestore.ArrayRemove([uid])})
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
        if uid in (deadline.get("confirmations") or []):
            updates["confirmations"] = [
                c for c in deadline["confirmations"] if c != uid
            ]
        if updates:
            db.collection("deadlines").document(deadline["id"]).update(updates)

    # Groups: membership removed, tasks anonymized, invites revoked.
    for snap in (
        db.collection("groups")
        .where(filter=FieldFilter("members", "array_contains", uid))
        .stream()
    ):
        snap.reference.update({"members": firestore.ArrayRemove([uid])})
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
            if data.get("crUid") == uid:
                updates["crUid"] = None
            if updates:
                snap.reference.update(updates)
    community_id = profile.get("communityId")
    if community_id:
        ref = db.collection("communities").document(community_id)
        if ref.get().exists:
            ref.update({"members": firestore.ArrayRemove([uid])})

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
    for snap in (
        db.collection("crClaims")
        .where(filter=FieldFilter("claimantUid", "==", uid))
        .stream()
    ):
        data = snap.to_dict() or {}
        if data.get("status") == "pending":
            snap.reference.update({"status": "withdrawn", "decidedAt": utc_now()})

    for collection in _OWNED_COLLECTIONS:
        _delete_owned(db, collection, "uid", uid)
    plan_ref = db.collection("plans").document(uid)
    if plan_ref.get().exists:
        plan_ref.delete()

    # Tombstone first so the account stops working even if auth deletion
    # needs a retry, then delete the profile and the auth user.
    user_ref = db.collection("users").document(uid)
    if user_ref.get().exists:
        user_ref.set(
            {"uid": uid, "deleted": True, "onboarded": False, "deletedAt": utc_now()},
            merge=False,
        )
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
