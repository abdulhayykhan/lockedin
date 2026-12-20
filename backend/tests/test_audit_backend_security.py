"""Regression tests for the backend security audit HIGH fixes.

Covers: content-hash proof of possession, cross-tenant sectionId
queries, admin report target-tenant authorization, Study Buddy prompt
minimization and BYOK exclusion, OTP atomicity/HMAC/IP trust, upload
quota/pending/orphan/object verification, moderation fail-closed and
rename/tags/long-text, BYOK decryptable-only bucket, atomic idempotent
blob refcounts, and Supabase document-store RLS.
"""

import asyncio
import base64
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from tests.conftest import UNI, auth
from tests.pdf_fixture import make_pdf

OTHER_UNI = "ned-uet"
PDF = make_pdf("Lecture 9 AVL trees rotations")
DIGEST = hashlib.sha256(PDF).hexdigest()


def _user(db, uid, uni=UNI, role="student", **extra):
    db.collection("users").document(uid).set(
        {
            "uid": uid,
            "email": f"{uid}@example.edu.pk",
            "name": uid.title(),
            "uniId": uni,
            "role": role,
            "semester": 3,
            "courses": ["CS2001"],
            "sectionIds": ["BSCS-3A-CS2001"],
            "onboarded": True,
            **extra,
        }
    )


# ------------------------------------------------- 1. proof of possession


def test_tracker_and_group_hash_only_uploads_rejected(db):
    from app.agents.orchestrator import resolve_upload_path
    from app.auth import CurrentUser

    user = CurrentUser(uid="alice", email="alice@nu.edu.pk", role="student", uni_id=UNI)
    with pytest.raises(HTTPException) as exc:
        resolve_upload_path(db, None, DIGEST, user, UNI)
    assert exc.value.status_code == 400
    # Another student's folder is rejected even with a matching hash.
    with pytest.raises(HTTPException):
        resolve_upload_path(
            db, f"tenants/{UNI}/users/bob/vault/x/f.pdf", DIGEST, user, UNI
        )


def test_search_group_key_is_not_raw_content_hash(client, db):
    db.collection("users").document("alice").update({"sectionIds": []})
    db.collection("vaultItems").document("v1").set(
        {
            "uid": "alice", "uniId": UNI, "title": "SVM notes", "courseId": "CS2001",
            "semester": 3, "visibility": "university", "contentHash": DIGEST,
            "createdAt": "2026-01-01T00:00:00+00:00",
        }
    )
    res = client.get("/api/vault/search?q=SVM", headers=auth("alice"))
    assert res.status_code == 200, res.text
    assert DIGEST not in res.text
    assert res.json()["groups"][0]["key"] != DIGEST


# ------------------------------------------- 2. cross-tenant sectionId


def test_section_notes_and_deadlines_are_tenant_scoped(client, db):
    _user(db, "alice")
    db.collection("universities").document(UNI).collection("sections").document(
        "BSCS-3A-CS2001"
    ).set({"id": "BSCS-3A-CS2001", "uniId": UNI, "courseId": "CS2001",
           "members": ["alice"], "crUid": None})
    for uni, title in ((UNI, "Ours"), (OTHER_UNI, "Theirs secret")):
        db.collection("notesHub").document(f"note-{uni}").set(
            {"uid": "bob", "uniId": uni, "sectionId": "BSCS-3A-CS2001",
             "title": title, "content": title, "upvotes": []}
        )
    res = client.get("/api/sections/BSCS-3A-CS2001", headers=auth("alice"))
    assert res.status_code == 200, res.text
    assert [n["title"] for n in res.json()["notes"]] == ["Ours"]

    # A same-named section deadline in another university must not be
    # treated as a conflict or demoted by this section's sync.
    from app.agents import section_sync

    db.collection("deadlines").document("other-dl").set(
        {"uniId": OTHER_UNI, "sectionId": "BSCS-3A-CS2001", "courseId": "CS2001",
         "type": "quiz", "title": "Quiz 1", "dueAt": "2026-12-20",
         "status": "confirmed", "confirmedByCr": True}
    )
    result = section_sync.sync_section_deadlines(
        db,
        uni_id=UNI,
        section={"id": "BSCS-3A-CS2001", "courseId": "CS2001"},
        items=[{"courseId": "CS2001", "type": "quiz", "title": "Quiz 1",
                "dueAt": "2026-12-21", "topics": [], "notes": ""}],
        actor_uid="alice",
        is_cr_publish=False,
    )
    assert result["conflicts"] == []
    other = db.collection("deadlines").document("other-dl").get().to_dict()
    assert other["status"] == "confirmed"


# -------------------------------------- 3. admin report target tenant


def _seed_cross_tenant_report(db):
    _user(db, "admina", role="university_admin")
    _user(db, "adminc", uni=OTHER_UNI, role="university_admin")
    db.collection("posts").document("post1").set(
        {"uid": "carol", "uniId": OTHER_UNI, "visibility": "public",
         "title": "Hello", "content": "Public post"}
    )
    db.collection("reports").document("rep1").set(
        {"reporterUid": "alice", "reportedUid": "carol", "uniId": UNI,
         "targetUniId": OTHER_UNI, "targetType": "post", "targetId": "post1",
         "status": "pending", "createdAt": "2026-01-01T00:00:00+00:00"}
    )


def test_reporter_university_admin_cannot_remove_other_tenant_content(client, db):
    _seed_cross_tenant_report(db)
    for action in ("remove_content", "restrict_sharing", "warn"):
        res = client.post(
            "/api/admin/reports/rep1/resolve",
            headers=auth("admina"),
            json={"action": action},
        )
        assert res.status_code == 403, (action, res.text)
    assert db.collection("posts").document("post1").get().exists
    assert not db.collection("users").document("carol").get().to_dict().get(
        "sharingRestricted"
    )
    # The target university's admin can act.
    res = client.post(
        "/api/admin/reports/rep1/resolve",
        headers=auth("adminc"),
        json={"action": "remove_content"},
    )
    assert res.status_code == 200, res.text
    assert not db.collection("posts").document("post1").get().exists


def test_reporter_university_admin_can_dismiss(client, db):
    _seed_cross_tenant_report(db)
    res = client.post(
        "/api/admin/reports/rep1/resolve",
        headers=auth("admina"),
        json={"action": "dismiss"},
    )
    assert res.status_code == 200, res.text
    assert db.collection("posts").document("post1").get().exists


# --------------------------------- 4. Study Buddy prompt / BYOK exclusion


def test_study_buddy_prompt_excludes_other_students_private_fields(monkeypatch):
    from app.agents import study_buddy_match
    from app.models.social import StudyBuddyMatchResult

    captured = {}

    async def fake_run(agent, parts, schema, user_id):
        captured["prompt"] = parts[0].text
        captured["agent"] = agent.name
        return StudyBuddyMatchResult(suggestions=[])

    monkeypatch.setattr(study_buddy_match, "run_structured_agent", fake_run)
    profile = {"uniId": UNI, "courses": ["CS2001"], "weakTopics": ["Heaps"],
               "skills": ["Python"], "goals": "My own goal"}
    candidates = [{
        "uid": "carol", "name": "Carol", "uniId": OTHER_UNI,
        "courses": ["CS2001"], "skills": ["Java"],
        "weakTopics": ["RecursionSecret"], "goals": "CarolSecretGoal",
    }]
    asyncio.run(study_buddy_match.run(profile, candidates, "alice"))
    assert "RecursionSecret" not in captured["prompt"]
    assert "CarolSecretGoal" not in captured["prompt"]
    assert "Carol" in captured["prompt"] and "CS2001" in captured["prompt"]


def test_multi_student_agents_never_use_byok(db, monkeypatch):
    from app.agents import runtime

    monkeypatch.setenv(
        "BYOK_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode("ascii")
    )
    from app.services import byok

    byok.save_credential(
        db, uid="alice", uni_id=UNI, provider="openai",
        model="gpt-4o-mini", api_key="sk-test-1234567890",
    )
    assert byok.has_connected_key(db, "alice") is True
    for name in ("moderation", "study_buddy_match", "group_project_manager"):
        agent = SimpleNamespace(name=name, model="gemini-3.5-flash-lite")
        attempted, result = asyncio.run(
            runtime._try_byok(agent, [], object, "alice")
        )
        assert (attempted, result) == (False, None), name


# ------------------------------------------------------------- 5. OTP


def _otp_settings(monkeypatch, **env):
    from app.config import get_settings

    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-password-secret")
    for key, value in env.items():
        monkeypatch.setenv(key, str(value))
    get_settings.cache_clear()
    return get_settings()


def test_otp_subject_has_no_code_and_hash_is_hmac(db, monkeypatch):
    from app.services import email_auth

    settings = _otp_settings(monkeypatch)
    msg = email_auth.build_otp_message(
        "sender@example.com", "alice@nu.edu.pk", "123456", "FAST", 10
    )
    assert "123456" not in msg["Subject"]
    assert msg["Subject"] == "lockedin sign-in code"
    assert msg["From"] == "lockedin <sender@example.com>"
    assert msg["Reply-To"] == "lockedin <sender@example.com>"
    assert msg["Auto-Submitted"] == "auto-generated"
    plain = msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    assert "mark it as Not junk" in plain
    assert "mark it as Not junk" in html
    assert email_auth.sender_header("lockedin Support <sender@example.com>") == (
        "lockedin Support <sender@example.com>"
    )
    secret = email_auth._otp_secret(settings)
    assert secret
    digest = email_auth.hash_otp("salt", "123456", "alice@nu.edu.pk", secret)
    plain = hashlib.sha256(b"salt:alice@nu.edu.pk:123456").hexdigest()
    assert digest != plain
    # Bound to the email: same code/salt for another mailbox differs.
    assert digest != email_auth.hash_otp("salt", "123456", "bob@nu.edu.pk", secret)


def test_otp_verify_attempts_and_ip_limit(db, monkeypatch):
    from app.services import email_auth

    settings = _otp_settings(monkeypatch, OTP_MAX_ATTEMPTS=3,
                             OTP_VERIFY_IP_MAX_PER_HOUR=100)
    sent = {}
    monkeypatch.setattr(
        email_auth, "_send_via_smtp_sync",
        lambda s, r, code, uni: sent.update(code=code),
    )
    asyncio.run(email_auth.issue_email_otp(
        db, settings, "alice@nu.edu.pk", {"id": UNI, "name": "FAST"},
        client_ip="203.0.113.9",
    ))
    wrong = "000000" if sent["code"] != "000000" else "999999"
    for _ in range(2):
        with pytest.raises(HTTPException) as exc:
            email_auth.verify_email_otp(
                db, settings, "alice@nu.edu.pk", wrong, client_ip="203.0.113.9"
            )
        assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        email_auth.verify_email_otp(
            db, settings, "alice@nu.edu.pk", wrong, client_ip="203.0.113.9"
        )
    assert exc.value.status_code == 429
    # Code is consumed by the attempt limit even for the right code.
    with pytest.raises(HTTPException):
        email_auth.verify_email_otp(
            db, settings, "alice@nu.edu.pk", sent["code"], client_ip="203.0.113.9"
        )


def test_otp_verify_ip_cap(db, monkeypatch):
    from app.services import email_auth

    settings = _otp_settings(monkeypatch, OTP_VERIFY_IP_MAX_PER_HOUR=2)
    for _ in range(2):
        with pytest.raises(HTTPException) as exc:
            email_auth.verify_email_otp(
                db, settings, "alice@nu.edu.pk", "123456", client_ip="198.51.100.4"
            )
        assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        email_auth.verify_email_otp(
            db, settings, "alice@nu.edu.pk", "123456", client_ip="198.51.100.4"
        )
    assert exc.value.status_code == 429


def test_client_ip_trusts_only_proxy_hops(monkeypatch):
    from app.config import get_settings
    from app.routers.auth import _extract_client_ip

    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    # Client-prepended spoofed entry is ignored; edge-appended wins.
    req = SimpleNamespace(
        headers={"x-forwarded-for": "1.2.3.4, 203.0.113.9", "x-real-ip": "5.6.7.8"},
        client=SimpleNamespace(host="10.0.0.1"),
    )
    assert _extract_client_ip(req) == "203.0.113.9"
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "0")
    get_settings.cache_clear()
    assert _extract_client_ip(req) == "10.0.0.1"
    get_settings.cache_clear()


# ------------------------------------- 6. upload quota/pending/orphans


def test_upload_quota_and_pending_caps(client, db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("MAX_PENDING_UPLOADS", "2")
    get_settings.cache_clear()
    try:
        for i in range(2):
            res = client.post("/api/vault/upload-url", headers=auth("alice"), json={
                "fileName": f"f{i}.pdf", "mimeType": "application/pdf",
                "sizeBytes": 1000})
            assert res.status_code == 200, res.text
        res = client.post("/api/vault/upload-url", headers=auth("alice"), json={
            "fileName": "f3.pdf", "mimeType": "application/pdf", "sizeBytes": 1000})
        assert res.status_code == 429, res.text
        assert len(db.all("pendingUploads")) == 2
    finally:
        get_settings.cache_clear()


def test_upload_storage_quota(client, db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("MAX_USER_STORAGE_MB", "1")
    get_settings.cache_clear()
    try:
        db.collection("vaultItems").document("big").set(
            {"uid": "alice", "uniId": UNI, "kind": "file",
             "sizeBytes": 1024 * 1024 - 500}
        )
        res = client.post("/api/vault/upload-url", headers=auth("alice"), json={
            "fileName": "f.pdf", "mimeType": "application/pdf", "sizeBytes": 1000})
        assert res.status_code == 413, res.text
    finally:
        get_settings.cache_clear()


def test_expired_pending_upload_orphan_cleanup(db, fake_storage):
    from app.services import uploads

    path = f"tenants/{UNI}/users/alice/vault/orphan/f.pdf"
    uploads.reserve_upload(
        db, uid="alice", uni_id=UNI, storage_path=path, size_bytes=100,
        mime_type="application/pdf", file_name="f.pdf",
    )
    fake_storage.blobs[path] = PDF
    for doc in db.all("pendingUploads").values():
        pass
    pending_id = next(iter(db.all("pendingUploads")))
    db.collection("pendingUploads").document(pending_id).update(
        {"expiresAtEpoch": 0}
    )
    result = uploads.cleanup_expired_uploads(db)
    assert result["objectsDeleted"] == 1
    assert path not in fake_storage.blobs
    assert db.all("pendingUploads") == {}
    quota = db.collection("uploadQuota").document("alice").get().to_dict()
    assert quota["pendingCount"] == 0 and quota["pendingBytes"] == 0


def test_ingest_rejects_type_mismatch_and_oversize_object(
    client, db, fake_storage
):
    # Declared PDF, actual bytes are not a PDF.
    grant = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "evil.pdf", "mimeType": "application/pdf", "sizeBytes": 100})
    path = grant.json()["storagePath"]
    fake_storage.blobs[path] = b"MZ" + b"\x00" * 50
    res = client.post("/api/vault/ingest", headers=auth("alice"), json={
        "kind": "file", "storagePath": path, "fileName": "evil.pdf",
        "mimeType": "application/pdf", "sizeBytes": 100})
    assert res.status_code == 415, res.text
    assert path not in fake_storage.blobs  # orphan removed
    assert db.all("pendingUploads") == {}  # reservation freed

    # Actual object larger than the reserved slot.
    grant = client.post("/api/vault/upload-url", headers=auth("alice"), json={
        "fileName": "small.pdf", "mimeType": "application/pdf", "sizeBytes": 10})
    path = grant.json()["storagePath"]
    fake_storage.blobs[path] = PDF
    res = client.post("/api/vault/ingest", headers=auth("alice"), json={
        "kind": "file", "storagePath": path, "fileName": "small.pdf",
        "mimeType": "application/pdf", "sizeBytes": 10})
    assert res.status_code == 413, res.text


# ------------------------------------------------------- 7. moderation


def test_moderation_decision_is_explicit():
    from app.agents.moderation import ModerationResult

    with pytest.raises(ValidationError):
        ModerationResult(reason="no decision given")
    with pytest.raises(ValidationError):
        ModerationResult(decision="maybe")


def test_moderation_reviews_long_text_in_chunks(monkeypatch):
    from app.agents import moderation

    seen_lengths = []

    async def fake_chunk(text, *, context, user_id, **kwargs):
        seen_lengths.append(len(text))
        decision = "block" if "BADTAIL" in text else "allow"
        return moderation.ModerationResult(decision=decision, reason="chunk")

    monkeypatch.setattr(moderation, "_run_chunk", fake_chunk)
    text = "a" * 65_000 + "BADTAIL"
    result = asyncio.run(moderation.run(text, context="test", user_id="alice"))
    assert result.decision == "block"
    assert sum(seen_lengths) == len(text)
    assert all(n <= moderation.MAX_REVIEW_CHARS for n in seen_lengths)
    too_long = asyncio.run(
        moderation.run("a" * (moderation.MAX_TOTAL_REVIEW_CHARS + 1),
                       context="test", user_id="alice")
    )
    assert too_long.decision == "escalate"


def test_rename_shared_item_runs_moderation(client, db, stubs):
    from app.agents.moderation import ModerationResult

    db.collection("vaultItems").document("v1").set(
        {"uid": "alice", "uniId": UNI, "kind": "note", "title": "Old",
         "visibility": "university", "courseId": "CS2001", "week": 1}
    )
    stubs.moderation = ModerationResult(decision="block", reason="Abuse")
    res = client.patch("/api/vault/items/v1", headers=auth("alice"), json={
        "courseId": "CS2001", "week": 1, "title": "Abusive new title"})
    assert res.status_code == 400, res.text
    assert db.collection("vaultItems").document("v1").get().to_dict()["title"] == "Old"
    # Private rename does not need moderation.
    db.collection("vaultItems").document("v1").update({"visibility": "private"})
    res = client.patch("/api/vault/items/v1", headers=auth("alice"), json={
        "courseId": "CS2001", "week": 1, "title": "Private rename"})
    assert res.status_code == 200, res.text


def test_merge_tags_onto_shared_item_runs_moderation(client, db, stubs):
    from app.agents.moderation import ModerationResult

    db.collection("vaultItems").document("v1").set(
        {"uid": "alice", "uniId": UNI, "kind": "note", "title": "Notes",
         "visibility": "university", "courseId": "CS2001", "tags": ["avl"],
         "contentHash": DIGEST}
    )
    db.collection("vaultItems").document("v2").set(
        {"uid": "alice", "uniId": UNI, "kind": "note", "title": "Notes copy",
         "visibility": "private", "courseId": "CS2001", "tags": ["abusive-tag"],
         "contentHash": DIGEST}
    )
    stubs.moderation = ModerationResult(decision="block", reason="Abuse")
    res = client.post("/api/vault/items/v1/merge-duplicates", headers=auth("alice"))
    assert res.status_code == 400, res.text
    primary = db.collection("vaultItems").document("v1").get().to_dict()
    assert primary["tags"] == ["avl"]


# ------------------------------------------- 8. BYOK bucket / platform


def test_undecryptable_byok_credential_gets_no_byok_bucket(db, monkeypatch):
    from app.services import byok

    monkeypatch.setenv(
        "BYOK_ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode("ascii")
    )
    db.collection("byokKeys").document("alice").set(
        {"uid": "alice", "provider": "openai", "model": "gpt-4o-mini",
         "nonce": base64.b64encode(b"0" * 12).decode(),
         "ciphertext": base64.b64encode(b"garbage-ciphertext").decode(),
         "last4": "1234", "status": "connected"}
    )
    assert byok.has_key_document(db, "alice") is True
    assert byok.has_connected_key(db, "alice") is False


# ------------------------------------------------ 9. blob refcounts


def test_blob_refcount_atomic_idempotent(db, fake_storage):
    from app.services import file_blobs

    path_a = f"tenants/{UNI}/users/alice/vault/a/f.pdf"
    path_b = f"tenants/{UNI}/users/bob/vault/b/f.pdf"
    fake_storage.blobs[path_a] = PDF
    fake_storage.blobs[path_b] = PDF
    assert file_blobs.register_blob(db, DIGEST, path_a, len(PDF), ref_id="item1") == path_a
    # Same item registering again (retry) counts once.
    assert file_blobs.register_blob(db, DIGEST, path_a, len(PDF), ref_id="item1") == path_a
    assert db.all("fileBlobs")[DIGEST]["refCount"] == 1
    # Second item dedupes to the canonical object; its upload is deleted.
    assert file_blobs.register_blob(db, DIGEST, path_b, len(PDF), ref_id="item2") == path_a
    assert db.all("fileBlobs")[DIGEST]["refCount"] == 2
    assert path_b not in fake_storage.blobs
    # Double release of the same item decrements once.
    file_blobs.release_blob(db, DIGEST, path_a, ref_id="item1")
    file_blobs.release_blob(db, DIGEST, path_a, ref_id="item1")
    assert db.all("fileBlobs")[DIGEST]["refCount"] == 1
    assert path_a in fake_storage.blobs
    file_blobs.release_blob(db, DIGEST, path_a, ref_id="item2")
    assert db.all("fileBlobs") == {}
    assert path_a not in fake_storage.blobs
    # Releasing again after deletion is a no-op for the canonical path
    # only when no digest record remains; unknown refs never go negative.
    file_blobs.register_blob(db, DIGEST, path_a, len(PDF), ref_id="item3")
    file_blobs.release_blob(db, DIGEST, path_a, ref_id="never-registered")
    assert db.all("fileBlobs")[DIGEST]["refCount"] == 1


# ------------------------------------------------- 10. Supabase RLS


def test_supabase_documents_are_service_role_only():
    sql = (
        Path(__file__).resolve().parents[2] / "supabase" / "lockedin_documents.sql"
    ).read_text()
    assert "alter table public.lockedin_documents enable row level security" in sql
    assert "revoke all on table public.lockedin_documents from public, anon, authenticated" in sql
    assert "revoke all on function public.lockedin_apply_transform(jsonb, jsonb) from public, anon, authenticated" in sql
    assert "revoke all on function public.lockedin_apply_ops(jsonb, jsonb) from public, anon, authenticated" in sql
    assert "grant execute on function public.lockedin_apply_ops(jsonb, jsonb) to service_role" in sql
    assert "create policy" not in sql.lower()
