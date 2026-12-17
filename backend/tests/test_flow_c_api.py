"""USER-FLOWS chunk C: safety, CR claims, rollover, admin, account data,
DMs, feed/rooms depth, link curation, vault search, push preferences."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import auth

UNI = "fast-nuces"
SEC_A = "BSAI-5A-AI-3202"
SEC_B = "BSAI-5A-CS-3110"


def setup_cohort(db, members=("alice", "bob"), cr_uid=None):
    for uid in members:
        db.collection("users").document(uid).update(
            {
                "name": uid.title(),
                "degree": "BSAI",
                "semester": 5,
                "sectionName": "BSAI-5A",
                "sectionIds": [SEC_A, SEC_B],
                "courses": ["AI-3202", "CS-3110"],
                "onboarded": True,
            }
        )
    for sec_id, course in ((SEC_A, "AI-3202"), (SEC_B, "CS-3110")):
        db.collection("universities").document(UNI).collection("sections").document(sec_id).set(
            {
                "name": "BSAI-5A",
                "courseId": course,
                "degree": "BSAI",
                "semester": 5,
                "members": list(members),
                "crUid": cr_uid,
            }
        )
    for course_id, title in (
        ("AI-3202", "Machine Learning"),
        ("CS-3110", "Database Systems"),
        ("AI-4201", "Deep Learning"),
    ):
        db.collection("universities").document(UNI).collection("courses").document(course_id).set(
            {"code": course_id, "title": title}
        )


def add_member(db, uid, email=None):
    db.collection("users").document(uid).set(
        {
            "email": email or f"{uid}@nu.edu.pk",
            "role": "student",
            "uniId": UNI,
            "name": uid.title(),
            "degree": "BSAI",
            "semester": 5,
            "sectionName": "BSAI-5A",
            "sectionIds": [SEC_A, SEC_B],
            "courses": ["AI-3202", "CS-3110"],
            "onboarded": True,
        }
    )
    for sec_id in (SEC_A, SEC_B):
        ref = db.collection("universities").document(UNI).collection("sections").document(sec_id)
        data = ref.get().to_dict()
        ref.update({"members": sorted(set(data["members"] + [uid]))})


# --------------------------------------------------------------------- CR


def test_self_claim_does_not_make_cr(client, db):
    setup_cohort(db)
    res = client.post("/api/cr/claims", headers=auth("alice"), json={"cohortId": "BSAI-5A"})
    assert res.status_code == 200, res.text
    claim = res.json()["claim"]
    assert claim["status"] == "pending" and claim["approvals"] == 0
    status = client.get("/api/cr/status", headers=auth("alice")).json()["cohorts"][0]
    assert status["crUid"] is None and status["isCr"] is False
    # Claim is visible to section members.
    bob_status = client.get("/api/cr/status", headers=auth("bob")).json()["cohorts"][0]
    assert bob_status["claims"][0]["claimantUid"] == "alice"
    # Self-approval denied.
    res = client.post(f"/api/cr/claims/{claim['id']}/approve", headers=auth("alice"))
    assert res.status_code == 403
    # Claimant has no CR authority (pin).
    item = db.collection("vaultItems").document("item1")
    item.set({"uid": "bob", "uniId": UNI, "title": "Notes", "visibility": "section",
              "sectionIds": [SEC_A], "createdAt": "2026-01-01T00:00:00+00:00"})
    res = client.post("/api/vault/items/item1/pin", headers=auth("alice"))
    assert res.status_code in (403, 404)


def test_cr_approval_threshold_propagates(client, db):
    setup_cohort(db)
    for uid in ("carol2", "dave", "erin"):
        add_member(db, uid)
    claim = client.post("/api/cr/claims", headers=auth("alice"),
                        json={"cohortId": "BSAI-5A"}).json()["claim"]
    for uid, expected_cr in (("bob", False), ("carol2", False), ("dave", True)):
        res = client.post(f"/api/cr/claims/{claim['id']}/approve", headers=auth(uid))
        assert res.status_code == 200, res.text
        assert res.json()["isCrNow"] is expected_cr
    for sec_id in (SEC_A, SEC_B):
        data = db.collection("universities").document(UNI).collection("sections").document(sec_id).get().to_dict()
        assert data["crUid"] == "alice"
    assert db.collection("users").document("alice").get().to_dict()["role"] == "cr"
    # Second claim while CR exists is denied.
    res = client.post("/api/cr/claims", headers=auth("bob"), json={"cohortId": "BSAI-5A"})
    assert res.status_code == 409
    # Audit entries exist.
    actions = [d.to_dict()["action"] for d in db.collection("adminAuditLog").stream()]
    assert "cr.claim_created" in actions and "cr.claim_approved" in actions


def test_cr_cross_section_and_cross_tenant_denied(client, db):
    setup_cohort(db)
    # carol is at ned-uet with no section: cannot claim or approve here.
    claim = client.post("/api/cr/claims", headers=auth("alice"),
                        json={"cohortId": "BSAI-5A"}).json()["claim"]
    res = client.post(f"/api/cr/claims/{claim['id']}/approve", headers=auth("carol"))
    assert res.status_code in (403, 404)
    res = client.post("/api/cr/claims", headers=auth("carol"), json={"cohortId": "BSAI-5A"})
    assert res.status_code in (403, 404)


def test_bare_role_cr_grants_nothing(client, db):
    setup_cohort(db)
    db.collection("users").document("alice").update({"role": "cr"})
    status = client.get("/api/cr/status", headers=auth("alice")).json()["cohorts"][0]
    assert status["isCr"] is False and status["canClaim"] is True
    from app.agents.section_sync import is_section_cr
    section = {"crUid": None, "members": ["alice"]}
    assert is_section_cr(section, "alice", "cr") is False
    assert is_section_cr({"crUid": "alice"}, "alice", "student") is True


def test_cr_transfer_resign_and_admin_override(client, db, monkeypatch):
    setup_cohort(db, cr_uid="alice")
    db.collection("users").document("alice").update({"role": "cr"})
    # Non-CR cannot transfer.
    res = client.post("/api/cr/transfer", headers=auth("bob"),
                      json={"cohortId": "BSAI-5A", "targetUid": "bob"})
    assert res.status_code == 403
    # CR transfers to a cohort member.
    res = client.post("/api/cr/transfer", headers=auth("alice"),
                      json={"cohortId": "BSAI-5A", "targetUid": "bob"})
    assert res.status_code == 200, res.text
    assert db.collection("universities").document(UNI).collection("sections").document(SEC_A).get().to_dict()["crUid"] == "bob"
    # Resign.
    res = client.post("/api/cr/resign", headers=auth("bob"), json={"cohortId": "BSAI-5A"})
    assert res.status_code == 200
    assert db.collection("universities").document(UNI).collection("sections").document(SEC_A).get().to_dict()["crUid"] is None
    # Admin override via env allowlist, then revoke.
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "alice@nu.edu.pk")
    res = client.post("/api/admin/cr", headers=auth("alice"),
                      json={"uniId": UNI, "cohortId": "BSAI-5A", "crUid": "bob", "reason": "verified"})
    assert res.status_code == 200, res.text
    res = client.post("/api/admin/cr", headers=auth("alice"),
                      json={"uniId": UNI, "cohortId": "BSAI-5A", "crUid": None, "reason": "revoke"})
    assert res.status_code == 200
    assert db.collection("universities").document(UNI).collection("sections").document(SEC_A).get().to_dict()["crUid"] is None


def test_admin_approves_claim_without_classmates(client, db, monkeypatch):
    setup_cohort(db)
    claim = client.post("/api/cr/claims", headers=auth("alice"),
                        json={"cohortId": "BSAI-5A"}).json()["claim"]
    monkeypatch.setenv("UNIVERSITY_ADMIN_EMAILS", "bob@nu.edu.pk")
    res = client.post(f"/api/admin/cr/claims/{claim['id']}/approve", headers=auth("bob"))
    assert res.status_code == 200, res.text
    assert db.collection("universities").document(UNI).collection("sections").document(SEC_B).get().to_dict()["crUid"] == "alice"


# ----------------------------------------------------------------- safety


def test_report_dedupe_and_expectation(client, db):
    db.collection("posts").document("p1").set(
        {"uid": "bob", "uniId": UNI, "title": "hi", "content": "hello", "visibility": "university", "createdAt": "2026-01-01T00:00:00+00:00"})
    payload = {"targetType": "post", "targetId": "p1", "category": "harassment", "details": "bad"}
    res = client.post("/api/safety/reports", headers=auth("alice"), json=payload)
    assert res.status_code == 200, res.text
    assert "24 hours" in res.json()["responseExpectation"]
    res2 = client.post("/api/safety/reports", headers=auth("alice"), json=payload)
    assert res2.json()["alreadyReported"] is True
    # Private/inaccessible target is a 404, not a leak.
    db.collection("vaultItems").document("priv").set(
        {"uid": "bob", "uniId": UNI, "title": "Secret", "visibility": "private"})
    res3 = client.post("/api/safety/reports", headers=auth("alice"),
                       json={"targetType": "vault_item", "targetId": "priv", "category": "spam"})
    assert res3.status_code == 404
    mine = client.get("/api/safety/reports/mine", headers=auth("alice")).json()
    assert len(mine["reports"]) == 1


def test_block_prevents_interaction_and_hides_content(client, db):
    db.collection("posts").document("p1").set(
        {"uid": "bob", "uniId": UNI, "title": "hi", "content": "hello", "visibility": "university", "likes": [], "saves": [],
         "createdAt": "2026-01-01T00:00:00+00:00"})
    res = client.post("/api/safety/blocks", headers=auth("alice"), json={"targetUid": "bob"})
    assert res.status_code == 200
    feed = client.get("/api/social/posts", headers=auth("alice")).json()
    assert all(p["id"] != "p1" for p in feed["posts"])
    assert client.post("/api/social/posts/p1/like", headers=auth("alice")).status_code == 403
    assert client.post("/api/social/connections/request", headers=auth("alice"),
                       json={"targetUid": "bob"}).status_code == 403
    assert client.post("/api/messages/bob", headers=auth("alice"),
                       json={"text": "hi"}).status_code == 403
    # Unblock restores visibility.
    assert client.delete("/api/safety/blocks/bob", headers=auth("alice")).status_code == 200
    feed = client.get("/api/social/posts", headers=auth("alice")).json()
    assert any(p["id"] == "p1" for p in feed["posts"])


def test_admin_queue_tenant_scope_and_resolve(client, db, monkeypatch):
    db.collection("posts").document("p1").set(
        {"uid": "bob", "uniId": UNI, "title": "spam", "content": "spammy", "visibility": "university", "createdAt": "2026-01-01T00:00:00+00:00"})
    client.post("/api/safety/reports", headers=auth("alice"),
                json={"targetType": "post", "targetId": "p1", "category": "spam"})
    # Student denied.
    assert client.get("/api/admin/reports", headers=auth("alice")).status_code == 403
    # University admin of another tenant denied for this tenant's queue items.
    monkeypatch.setenv("UNIVERSITY_ADMIN_EMAILS", "carol@neduet.edu.pk")
    queue = client.get("/api/admin/reports", headers=auth("carol")).json()
    assert queue["reports"] == []
    # Platform admin sees and resolves with content removal + audit.
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "alice@nu.edu.pk")
    queue = client.get("/api/admin/reports", headers=auth("alice")).json()
    assert len(queue["reports"]) == 1
    report_id = queue["reports"][0]["id"]
    res = client.post(f"/api/admin/reports/{report_id}/resolve", headers=auth("alice"),
                      json={"action": "remove_content", "note": "spam"})
    assert res.status_code == 200, res.text
    assert db.collection("posts").document("p1").get().exists is False
    audit = client.get("/api/admin/audit", headers=auth("alice")).json()["entries"]
    assert any(e["action"].startswith("report.") for e in audit)


def test_admin_catalog_launch_and_stale(client, db, monkeypatch):
    setup_cohort(db, cr_uid="ghost")
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "alice@nu.edu.pk")
    db.collection("universities").document(UNI).set({"name": "FAST NUCES", "pilotStatus": "opening_soon"})
    res = client.post(f"/api/admin/universities/{UNI}/courses", headers=auth("alice"),
                      json={"code": "CS-3110", "title": "Databases"})
    assert res.status_code == 200
    res = client.post(f"/api/admin/universities/{UNI}/sections", headers=auth("alice"),
                      json={"name": "BSAI-5B", "courseId": "CS-3110"})
    assert res.status_code == 200
    stale = client.get("/api/admin/cr/stale", headers=auth("alice")).json()
    assert any("missing or not onboarded" in " ".join(s["reasons"]) for s in stale["stale"])
    checklist = client.patch(
        f"/api/admin/universities/{UNI}/launch-checklist", headers=auth("alice"),
        json={"checklist": {"quotaWatch": True, "seedMaterial": True, "privacyTermsReviewed": True},
              "pilotStatus": "live"})
    assert checklist.status_code == 200, checklist.text
    assert checklist.json()["checklist"]["courseCount"] >= 1
    # Non-admin cannot touch catalog.
    assert client.post(f"/api/admin/universities/{UNI}/courses", headers=auth("bob"),
                       json={"code": "X-1", "title": "Nope"}).status_code == 403


# --------------------------------------------------------------------- DM


def connect(db, a="alice", b="bob"):
    pair = "__".join(sorted([a, b]))
    db.collection("connections").document(pair).set(
        {"id": pair, "users": [a, b], "fromUid": a, "toUid": b, "status": "accepted"})


def test_dm_connection_scoped_and_allow_messages(client, db):
    res = client.post("/api/messages/bob", headers=auth("alice"), json={"text": "hi"})
    assert res.status_code == 403
    connect(db)
    res = client.post("/api/messages/bob", headers=auth("alice"), json={"text": "hi bob"})
    assert res.status_code == 200, res.text
    thread = client.get("/api/messages/alice", headers=auth("bob")).json()
    assert thread["messages"][0]["text"] == "hi bob"
    threads = client.get("/api/messages/threads", headers=auth("bob")).json()["threads"]
    assert threads and threads[0]["unread"] == 1
    client.post("/api/messages/alice/read", headers=auth("bob"))
    threads = client.get("/api/messages/threads", headers=auth("bob")).json()["threads"]
    assert threads[0]["unread"] == 0
    # allowMessages none blocks even connections.
    db.collection("users").document("bob").update({"privacy": {"allowMessages": "none"}})
    res = client.post("/api/messages/bob", headers=auth("alice"), json={"text": "again"})
    assert res.status_code == 403


def test_dm_moderation_blocks(client, db, stubs):
    connect(db)
    stubs.moderation = stubs.moderation.model_copy(update={"decision": "block"})
    res = client.post("/api/messages/bob", headers=auth("alice"), json={"text": "bad"})
    assert res.status_code in (400, 409)


# -------------------------------------------------------------- feed/rooms


def test_feed_saved_order_and_delete_own(client, db):
    for pid, likes in (("p1", ["bob"]), ("p2", [])):
        db.collection("posts").document(pid).set(
            {"uid": "alice", "uniId": UNI, "title": pid, "content": pid, "visibility": "university", "likes": likes, "saves": ["alice"],
             "createdAt": f"2026-01-0{1 if pid == 'p1' else 2}T00:00:00+00:00"})
    top = client.get("/api/social/posts?order=top", headers=auth("alice")).json()
    assert top["posts"][0]["id"] == "p1" and "ordering" in top
    saved = client.get("/api/social/posts?view=saved", headers=auth("alice")).json()
    assert {p["id"] for p in saved["posts"]} == {"p1", "p2"}
    assert client.delete("/api/social/posts/p1", headers=auth("bob")).status_code in (403, 404)
    assert client.delete("/api/social/posts/p1", headers=auth("alice")).status_code == 200


def test_rooms_agenda_summary_leave_delete_own(client, db):
    room = client.post("/api/social/rooms", headers=auth("alice"),
                       json={"name": "ML revision", "topic": "ML", "description": "revise", "agenda": "SVM then trees"}).json()["room"]
    assert room["agenda"] == "SVM then trees"
    msg = client.post(f"/api/social/rooms/{room['id']}/messages", headers=auth("alice"),
                      json={"text": "starting with SVM"}).json()["message"]
    # Non-member cannot read.
    assert client.get(f"/api/social/rooms/{room['id']}/messages", headers=auth("bob")).status_code == 403
    client.post(f"/api/social/rooms/{room['id']}/join", headers=auth("bob"))
    summary = client.post(f"/api/social/rooms/{room['id']}/summary", headers=auth("bob")).json()["summary"]
    assert summary["messageCount"] == 1 and summary["agenda"] == "SVM then trees"
    # Only author deletes own message.
    assert client.delete(f"/api/social/rooms/{room['id']}/messages/{msg['id']}",
                         headers=auth("bob")).status_code in (403, 404)
    assert client.delete(f"/api/social/rooms/{room['id']}/messages/{msg['id']}",
                         headers=auth("alice")).status_code == 200
    assert client.post(f"/api/social/rooms/{room['id']}/leave", headers=auth("bob")).status_code == 200


# ---------------------------------------------------------------- rollover


def test_rollover_preview_confirm_undo(client, db):
    setup_cohort(db, cr_uid="alice")
    db.collection("users").document("alice").update(
        {"role": "cr", "weakTopics": [{"topic": "SVM", "courseId": "AI-3202", "semester": 5}]})
    db.collection("deadlines").document("d1").set(
        {"uniId": UNI, "sectionId": SEC_A, "title": "Quiz", "courseId": "AI-3202",
         "dueAt": "2026-01-10T00:00:00+00:00", "status": "confirmed", "createdBy": "alice"})
    db.collection("plans").document("alice").set({"uid": "alice", "tasks": [{"id": "t1", "title": "old"}]})
    payload = {"semester": 6, "sectionName": "BSAI-6A", "courseIds": ["AI-4201"]}
    preview = client.post("/api/rollover/preview", headers=auth("alice"), json=payload)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["archive"]["deadlineCount"] == 1 and body["consequences"]
    assert body["carryForward"]["weakTopics"]
    res = client.post("/api/rollover/confirm", headers=auth("alice"),
                      json={**payload, "confirm": True})
    assert res.status_code == 200, res.text
    profile = db.collection("users").document("alice").get().to_dict()
    assert profile["semester"] == 6 and profile["sectionIds"] == ["BSAI-6A-AI-4201"]
    assert profile["archivedSectionIds"] == [SEC_A, SEC_B]
    new_section = db.collection("universities").document(UNI).collection("sections").document("BSAI-6A-AI-4201").get().to_dict()
    assert new_section["crUid"] is None
    old_section = db.collection("universities").document(UNI).collection("sections").document(SEC_A).get().to_dict()
    assert "alice" in old_section["archivedMemberUids"] and old_section["crUid"] is None
    # Past deadlines retained for the archive view.
    past = client.get("/api/rollover/past-deadlines", headers=auth("alice")).json()
    assert [d["id"] for d in past["deadlines"]] == ["d1"]
    # Undo restores.
    res = client.post("/api/rollover/undo", headers=auth("alice"))
    assert res.status_code == 200, res.text
    profile = db.collection("users").document("alice").get().to_dict()
    assert profile["semester"] == 5 and set(profile["sectionIds"]) == {SEC_A, SEC_B}


def test_rollover_cr_conflict_handover_required(client, db):
    setup_cohort(db, cr_uid="alice")
    db.collection("deadlines").document("d1").set(
        {"uniId": UNI, "sectionId": SEC_A, "title": "Quiz date?", "courseId": "AI-3202",
         "dueAt": "2026-01-10T00:00:00+00:00", "status": "conflict", "createdBy": "bob"})
    payload = {"semester": 6, "sectionName": "BSAI-6A", "courseIds": ["AI-4201"], "confirm": True}
    res = client.post("/api/rollover/confirm", headers=auth("alice"), json=payload)
    assert res.status_code == 400
    res = client.post("/api/rollover/confirm", headers=auth("alice"),
                      json={**payload, "conflictHandovers": [{"deadlineId": "d1", "note": "Teacher to confirm"}]})
    assert res.status_code == 200, res.text


def test_semester_report_opt_in_publish(client, db):
    setup_cohort(db)
    db.collection("vaultItems").document("v1").set(
        {"uid": "alice", "uniId": UNI, "title": "Notes", "visibility": "section",
         "semester": 5, "upvotes": ["bob"], "createdAt": "2026-01-01T00:00:00+00:00"})
    res = client.post("/api/rollover/report", headers=auth("alice"), json={"semester": 5})
    assert res.status_code == 200, res.text
    report = client.get("/api/rollover/report", headers=auth("alice")).json()["report"]
    assert report["status"] == "ready"
    assert report["data"]["materialContributed"] == 1
    assert report["publishHighlights"] is False
    res = client.patch(f"/api/rollover/report/{report['id']}", headers=auth("alice"),
                       json={"publishHighlights": True, "visibility": "university"})
    assert res.status_code == 200
    profile = db.collection("users").document("alice").get().to_dict()
    assert profile["semesterHighlights"]["semester"] == 5


# ------------------------------------------------------------- vault/search


def test_vault_search_groups_duplicates_with_credit(client, db):
    setup_cohort(db)
    for item_id, owner, created in (("v1", "alice", "2026-01-01T00:00:00+00:00"),
                                    ("v2", "bob", "2026-02-01T00:00:00+00:00")):
        db.collection("vaultItems").document(item_id).set(
            {"uid": owner, "uniId": UNI, "title": "SVM notes", "courseId": "AI-3202",
             "semester": 4, "visibility": "university", "contentHash": "abc",
             "contributorName": owner.title(), "createdAt": created})
    db.collection("vaultItems").document("v3").set(
        {"uid": "bob", "uniId": UNI, "title": "SVM private", "visibility": "private",
         "semester": 5, "createdAt": "2026-02-01T00:00:00+00:00"})
    res = client.get("/api/vault/search?q=SVM&includeArchive=true", headers=auth("alice"))
    assert res.status_code == 200, res.text
    groups = res.json()["groups"]
    assert len(groups) == 1
    assert groups[0]["primary"]["id"] == "v2"
    assert groups[0]["duplicateCount"] == 1
    assert set(groups[0]["contributors"]) == {"Alice", "Bob"}


def test_link_curation_blocks_private_targets():
    from app.services.link_curation import LinkFetchError, fetch_link

    def resolver(host):
        return ["127.0.0.1"]

    with pytest.raises(LinkFetchError):
        fetch_link("http://127.0.0.1/admin", resolver=resolver)
    with pytest.raises(LinkFetchError):
        fetch_link("http://example.com:8080/x", resolver=lambda h: ["93.184.216.34"])
    with pytest.raises(LinkFetchError):
        fetch_link("https://user:pass@example.com/x", resolver=lambda h: ["93.184.216.34"])
    with pytest.raises(LinkFetchError):
        fetch_link("http://intranet.local/x", resolver=lambda h: ["93.184.216.34"])


def test_link_fetch_extracts_text():
    from app.services.link_curation import fetch_link

    def opener(parsed, addresses, timeout, max_bytes):
        assert addresses == ["93.184.216.34"]
        return 200, {"content-type": "text/html"}, (
            b"<html><head><title>SVM Guide</title></head><body>"
            b"<script>ignore()</script><p>Support vector machines explained with margins, "
            b"kernels, and worked examples for revision.</p></body></html>"
        )

    result = fetch_link("https://example.com/svm", resolver=lambda h: ["93.184.216.34"], opener=opener)
    assert result["title"] == "SVM Guide"
    assert "Support vector" in result["text"] and "ignore" not in result["text"]


# --------------------------------------------------------- account/password


def test_password_change_and_recent_signin(client, db, monkeypatch):
    from app.routers import account as account_router

    calls = {}
    monkeypatch.setattr(account_router.fb_auth, "get_user",
                        lambda uid: type("U", (), {"provider_data": []})())
    monkeypatch.setattr(account_router.fb_auth, "update_user",
                        lambda uid, password: calls.update(uid=uid, password=password))
    monkeypatch.setattr(account_router.fb_auth, "revoke_refresh_tokens",
                        lambda uid: calls.update(revoked=uid))
    res = client.post("/api/auth/password", headers=auth("alice"),
                      json={"newPassword": "longenough1"})
    assert res.status_code == 200, res.text
    assert calls["uid"] == "alice"
    assert calls["revoked"] == "alice"  # other sessions are signed out
    assert client.post("/api/auth/password", headers=auth("alice"),
                       json={"newPassword": "short"}).status_code == 422


def test_export_and_no_self_service_deletion(client, db, monkeypatch):
    setup_cohort(db, cr_uid="alice")
    db.collection("vaultItems").document("v1").set(
        {"uid": "alice", "uniId": UNI, "title": "Shared", "visibility": "section",
         "sectionIds": [SEC_A], "createdAt": "2026-01-01T00:00:00+00:00"})
    db.collection("deadlines").document("d1").set(
        {"uniId": UNI, "sectionId": SEC_A, "title": "Quiz", "courseId": "AI-3202",
         "dueAt": "2026-01-10T00:00:00+00:00", "status": "confirmed", "createdBy": "alice"})
    db.collection("pushSubscriptions").document("s1").set(
        {"uid": "alice", "endpoint": "https://fcm.googleapis.com/x",
         "keys": {"p256dh": "secret", "auth": "secret"}})
    export = client.get("/api/account/export", headers=auth("alice"))
    assert export.status_code == 200
    assert "secret" not in export.text
    assert export.json()["vaultItems"][0]["title"] == "Shared"

    # Account deletion is not self-service: no user-facing route.
    res = client.post("/api/account/delete", headers=auth("alice"),
                      json={"email": "alice@nu.edu.pk", "confirm": "DELETE"})
    assert res.status_code == 404
    assert client.get("/api/account/deletion-rule",
                      headers=auth("alice")).status_code == 404
    # Manual deletion requests still run through the internal service.
    from app.services import account_data
    deleted = {}
    profile = db.collection("users").document("alice").get().to_dict()
    account_data.delete_account(
        db, uid="alice", profile=profile,
        delete_auth_user=lambda uid: deleted.update(uid=uid))
    assert deleted["uid"] == "alice"
    assert db.collection("users").document("alice").get().exists is False
    assert db.collection("vaultItems").document("v1").get().exists is False
    deadline = db.collection("deadlines").document("d1").get().to_dict()
    assert deadline["createdBy"] is None and deadline["createdByName"] == "Former student"
    section = db.collection("universities").document(UNI).collection("sections").document(SEC_A).get().to_dict()
    assert section["crUid"] is None and "alice" not in section["members"]


# ------------------------------------------------------- notification prefs


def test_notification_preferences_and_push_blocker(client, db, monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)
    res = client.get("/api/notifications/preferences", headers=auth("alice"))
    assert res.status_code == 200
    prefs = res.json()["preferences"]["categories"]
    assert prefs["deadlines"]["inApp"] is True and prefs["deadlines"]["push"] is False
    assert res.json()["push"]["configured"] is False
    assert "VAPID" in res.json()["push"]["blocker"]
    res = client.patch("/api/notifications/preferences", headers=auth("alice"),
                       json={"categories": {"messages": {"push": True}},
                             "quietHours": {"enabled": True, "start": "22:00", "end": "07:00",
                                            "timezone": "Asia/Karachi"}})
    assert res.json()["preferences"]["categories"]["messages"]["push"] is True
    # Subscribe is refused honestly while VAPID is unset.
    res = client.post("/api/notifications/push/subscribe", headers=auth("alice"),
                      json={"endpoint": "https://fcm.googleapis.com/fcm/send/x",
                            "keys": {"p256dh": "a", "auth": "b"}})
    assert res.status_code == 503


def test_push_subscription_validation_and_crypto(monkeypatch):
    from app.services import web_push

    keys = web_push.generate_vapid_keypair()
    monkeypatch.setenv("VAPID_PUBLIC_KEY", keys["publicKey"])
    monkeypatch.setenv("VAPID_PRIVATE_KEY", keys["privateKey"])
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:ops@example.edu")
    assert web_push.push_configured() is True
    with pytest.raises(ValueError):
        web_push.validate_subscription({"endpoint": "https://evil.example.com/push", "keys": {"p256dh": "x", "auth": "y"}})
    # Build a real subscription keypair and encrypt a payload.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import base64

    private = ec.generate_private_key(ec.SECP256R1())
    public_bytes = private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth_secret = base64.urlsafe_b64encode(b"0123456789abcdef").decode().rstrip("=")
    p256dh = base64.urlsafe_b64encode(public_bytes).decode().rstrip("=")
    subscription = {"endpoint": "https://fcm.googleapis.com/fcm/send/x",
                    "keys": {"p256dh": p256dh, "auth": auth_secret}}
    web_push.validate_subscription(subscription)
    body = web_push.encrypt_payload(subscription, b'{"title":"hi"}')
    assert len(body) > 86  # salt + record size + key id + ciphertext


def test_quiet_hours_logic():
    from app.services.safety import in_quiet_hours

    prefs = {"quietHours": {"enabled": True, "start": "22:00", "end": "07:00",
                            "timezone": "Asia/Karachi"}}
    night = datetime(2026, 1, 1, 23, 30, tzinfo=timezone(timedelta(hours=5)))
    noon = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=5)))
    assert in_quiet_hours(prefs, night) is True
    assert in_quiet_hours(prefs, noon) is False
