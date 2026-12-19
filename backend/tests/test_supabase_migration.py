"""Regression tests for the Supabase document store and backend sessions."""

import json
from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.services import document_store, session_auth
from app.services.document_store import (
    ArrayUnion,
    FieldFilter,
    Increment,
    SupabaseDocumentClient,
    TransactionConflict,
)
from tests.fakes import FakeFirestore


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.content = json.dumps(payload).encode()
        self.text = self.content.decode()

    def json(self):
        return self._payload


class FakeHTTP:
    def __init__(self):
        self.calls = []
        self.rows = [
            {
                "path": f"items/item-{i:04d}",
                "doc_id": f"item-{i:04d}",
                "data": {"uid": "alice", "onboarded": True, "members": ["alice"], "n": i},
                "version": 1,
            }
            for i in range(1005)
        ]

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        params = kwargs.get("params") or {}
        if path == "/rpc/lockedin_apply_ops":
            return FakeResponse({"ok": True})
        if "path" in params and params["path"].startswith("in."):
            wanted = [part.strip('"') for part in params["path"][4:-1].split(",")]
            return FakeResponse([row for row in self.rows if row["path"] in wanted])
        if "path" in params:
            wanted = params["path"].removeprefix("eq.")
            return FakeResponse([row for row in self.rows if row["path"] == wanted][:1])
        offset = int(params.get("offset") or 0)
        limit = int(params.get("limit") or 1000)
        return FakeResponse(self.rows[offset:offset + limit])


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-secret")
    get_settings.cache_clear()
    fake = FakeHTTP()
    monkeypatch.setattr(document_store.httpx, "Client", lambda **kwargs: fake)
    yield SupabaseDocumentClient(), fake
    get_settings.cache_clear()


def test_document_store_paginates_and_pushes_typed_filters(client):
    db, fake = client
    rows = list(
        db.collection("items")
        .where(filter=FieldFilter("onboarded", "==", True))
        .where(filter=FieldFilter("members", "array_contains", "alice"))
        .stream()
    )
    assert len(rows) == 1005
    list_calls = [call for call in fake.calls if call[1] == "/lockedin_documents"]
    assert [call[2]["params"]["offset"] for call in list_calls] == ["0", "1000"]
    assert list_calls[0][2]["params"]["data->>onboarded"] == "eq.true"
    assert list_calls[0][2]["params"]["data->members"] == 'cs.["alice"]'


def test_document_store_get_all_batches_and_preserves_missing(client):
    db, fake = client
    refs = [db.collection("items").document("item-0002"), db.collection("items").document("missing")]
    snaps = db.get_all(refs)
    assert [snap.exists for snap in snaps] == [True, False]
    assert len(fake.calls) == 1


def test_document_store_encodes_transforms_and_datetimes(client):
    db, fake = client
    when = datetime(2026, 12, 20, tzinfo=timezone.utc)
    db.collection("items").document("item-0001").set(
        {"members": ArrayUnion(["bob"]), "count": Increment(2), "when": when},
        merge=True,
    )
    op = fake.calls[-1][2]["json"]["ops"][0]
    assert op["merge"] is True
    assert op["data"]["members"]["__lockedin_transform__"] == "array_union"
    assert op["data"]["count"] == {"__lockedin_transform__": "increment", "value": 2}
    assert op["data"]["when"]["__lockedin_type__"] == "datetime"


def test_session_token_password_and_revocation(monkeypatch):
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-for-session-auth")
    get_settings.cache_clear()
    db = FakeFirestore()
    uid, configured = session_auth.upsert_verified_user(
        db, "Student@students.duet.edu.pk", "StrongPassword123"
    )
    assert configured is True
    assert session_auth.authenticate_password(
        db, "student@students.duet.edu.pk", "StrongPassword123"
    ) == uid
    assert session_auth.authenticate_password(
        db, "student@students.duet.edu.pk", "wrong-password"
    ) is None
    token = session_auth.mint_token(db, uid, "student@students.duet.edu.pk")
    payload = session_auth.verify_token(token)
    assert payload["uid"] == uid and payload["email_verified"] is True
    with pytest.raises(ValueError):
        session_auth.verify_token(token + "x")
    get_settings.cache_clear()


def test_session_preserves_migrated_profile_uid(monkeypatch):
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-for-session-auth")
    get_settings.cache_clear()
    db = FakeFirestore()
    db.collection("users").document("firebase-uid-123").set(
        {"email": "student@students.duet.edu.pk", "onboarded": True}
    )
    uid, _ = session_auth.upsert_verified_user(db, "student@students.duet.edu.pk", None)
    assert uid == "firebase-uid-123"
    get_settings.cache_clear()
