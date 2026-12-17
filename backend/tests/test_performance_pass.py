"""Performance pass: vault pagination, batched reads, gzip, count fallback."""

from tests.conftest import UNI, auth


def _seed_items(db, count=5):
    for i in range(count):
        db.collection("vaultItems").document(f"item-{i}").set(
            {
                "uid": "alice",
                "uniId": UNI,
                "title": f"Item {i}",
                "kind": "note",
                "visibility": "private",
                "createdAt": f"2026-12-0{i + 1}T00:00:00+00:00",
            }
        )


def test_vault_items_pagination(client, db):
    _seed_items(db)
    page1 = client.get("/api/vault/items?limit=2&offset=0", headers=auth("alice")).json()
    assert [i["id"] for i in page1["items"]] == ["item-4", "item-3"]
    assert page1["hasMore"] is True and page1["limit"] == 2
    page3 = client.get("/api/vault/items?limit=2&offset=4", headers=auth("alice")).json()
    assert [i["id"] for i in page3["items"]] == ["item-0"]
    assert page3["hasMore"] is False
    # Default page is unchanged for existing clients.
    full = client.get("/api/vault/items", headers=auth("alice")).json()
    assert len(full["items"]) == 5 and full["hasMore"] is False


def test_vault_items_limit_is_capped(client, db):
    _seed_items(db, count=3)
    body = client.get("/api/vault/items?limit=99999", headers=auth("alice")).json()
    assert body["limit"] == 500 and len(body["items"]) == 3


def test_profile_stats_count_without_streaming_all(client, db):
    _seed_items(db, count=4)
    body = client.get("/api/social/profile", headers=auth("alice")).json()
    assert body["stats"]["vaultItems"] == 4


def test_gzip_middleware_compresses_large_json(client, db):
    _seed_items(db, count=5)
    for i in range(5):
        db.collection("vaultItems").document(f"item-{i}").update(
            {"summary": "x" * 2000}
        )
    res = client.get(
        "/api/vault/items", headers={**auth("alice"), "Accept-Encoding": "gzip"}
    )
    assert res.status_code == 200
    assert res.headers.get("content-encoding") == "gzip"


def test_profile_me_returns_allowlisted_own_profile(client, db):
    res = client.get("/api/profile/me", headers=auth("alice"))
    assert res.status_code == 200
    profile = res.json()["profile"]
    assert profile["uniId"] == UNI and profile["onboarded"] is True
    assert "passwordHash" not in profile and "otp" not in profile


def test_profile_me_null_before_onboarding(client, db):
    res = client.get("/api/profile/me", headers=auth("new-student"))
    assert res.status_code == 200 and res.json() == {"profile": None}


def test_dashboard_bootstrap_aggregates_panels(client, db):
    res = client.get("/api/dashboard/bootstrap", headers=auth("alice"))
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"deadlines", "plan", "notifications", "activation", "weakTopics", "rollover"}
    assert "deadlines" in body["deadlines"] and "plan" in body["plan"]


def test_frontend_does_not_download_firestore_sdk():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "frontend/js"
    for js_path in root.rglob("*.js"):
        assert "firebase-firestore" not in js_path.read_text(), js_path


def test_dashboard_bootstrap_slow_panel_times_out_not_hangs(client, db, monkeypatch):
    import time

    from app.routers import bootstrap, tracker

    async def slow_deadlines(user=None, db=None):
        time.sleep(2)
        return {"deadlines": []}

    monkeypatch.setattr(tracker, "get_deadlines", slow_deadlines)
    monkeypatch.setattr(bootstrap, "PANEL_TIMEOUT_SECONDS", 0.2)
    started = time.perf_counter()
    res = client.get("/api/dashboard/bootstrap", headers=auth("alice"))
    elapsed = time.perf_counter() - started
    assert res.status_code == 200
    assert elapsed < 1.5
    body = res.json()
    assert "timed out" in body["deadlines"]["error"]
    assert "plan" in body["plan"]


def test_dashboard_js_has_no_stale_settled_references():
    from pathlib import Path

    js = (
        Path(__file__).resolve().parents[2]
        / "frontend/js/pages/dashboard.js"
    ).read_text()
    assert "settled" not in js
    assert "timeoutMs" in js
