"""Firestore read-quota regressions.

Spark reads exhausted production on 2026-12-19. These tests pin the
biggest avoidable scans: admin tabs loading every collection, and the
dashboard Finals summary scanning shared material it never returns.
"""

import asyncio

from app.main import quota_exception_handler
from app.routers.tenants import get_my_profile
from app.auth import CurrentUser
from app.services import admin_dashboard, finals_prep


def test_admin_users_loads_only_needed_collections_and_caches(db, monkeypatch):
    loaded = []

    def fake_rows(_db, collection, cap=None):
        loaded.append(collection)
        return [], False

    monkeypatch.setattr(admin_dashboard, "_rows", fake_rows)
    admin_dashboard.clear_load_cache()
    admin_dashboard.users(db, "fast-nuces")
    first = list(loaded)
    admin_dashboard.users(db, "fast-nuces")
    assert first == ["users", "vaultItems", "agentRuns", "byokKeys", "pushSubscriptions"]
    assert loaded == first


def test_finals_summary_does_not_scan_material(db, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("summary must not scan course material")

    monkeypatch.setattr(finals_prep, "course_material", explode)
    profile = {
        "onboarded": True,
        "uniId": "dawood-uet",
        "degree": "BSAI",
        "semester": 5,
    }
    body = finals_prep.summary(db, uid="student", profile=profile)
    assert body["eligible"] is True
    assert body["totalTopics"] == 153
    assert body["doneTopics"] == 0


def test_profile_me_reuses_auth_profile_without_firestore_read():
    class ExplodingDb:
        def collection(self, _name):
            raise AssertionError("profile/me should reuse the auth profile")

    user = CurrentUser(
        uid="alice",
        email="alice@students.duet.edu.pk",
        uni_id="dawood-uet",
        onboarded=True,
        profile={
            "name": "Alice",
            "email": "alice@students.duet.edu.pk",
            "uniId": "dawood-uet",
            "degree": "BSAI",
            "semester": 5,
            "onboarded": True,
        },
    )
    body = asyncio.run(get_my_profile(user=user, db=ExplodingDb()))
    assert body["profile"]["name"] == "Alice"
    assert body["profile"]["finalsPrepEligible"] is True


def test_quota_error_is_honest_503():
    class ResourceExhausted(Exception):
        pass

    response = asyncio.run(
        quota_exception_handler(None, ResourceExhausted("429 Quota exceeded"))
    )
    assert response.status_code == 503
    assert b"free data limit" in response.body
    assert b"PKT" in response.body
