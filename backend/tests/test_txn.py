"""Regression tests for Firestore transaction snapshot normalization.

Production ``Transaction.get(ref)`` returns a generator of snapshots.
Callbacks expect one snapshot, so both transaction helpers must unwrap
it. The upload quota path was the first production caller to hit this:
the first upload after quota reservations shipped failed with
``AttributeError: 'generator' object has no attribute 'exists'`` while
tests passed, because the fake returned a snapshot directly. The fake
now yields like production, and these tests pin the behavior.
"""

from app.services import firestore_txn, txn, uploads
from tests.fakes import FakeFirestore


def test_fake_transaction_get_yields_like_production():
    db = FakeFirestore()
    ref = db.collection("things").document("one")
    ref.set({"value": 1})
    result = db.transaction().get(ref)
    assert not hasattr(result, "exists")
    snapshots = list(result)
    assert len(snapshots) == 1
    assert snapshots[0].exists
    assert snapshots[0].to_dict() == {"value": 1}


def test_txn_helper_unwraps_generator_snapshot():
    db = FakeFirestore()
    ref = db.collection("things").document("one")
    ref.set({"value": 2})

    def read(t):
        snap = t.get(ref)
        assert snap.exists
        return snap.to_dict()["value"]

    assert txn.run_transaction(db, read) == 2


def test_firestore_txn_helper_unwraps_generator_snapshot():
    db = FakeFirestore()
    ref = db.collection("things").document("missing")

    def read(t):
        snap = t.get(ref)
        assert not snap.exists
        return snap.to_dict()

    assert firestore_txn.run_transaction(db, read) is None


def test_first_upload_reservation_creates_quota_doc():
    """The exact production failure: no uploadQuota doc exists yet."""
    db = FakeFirestore()
    assert db.all("uploadQuota") == {}

    result = uploads.reserve_upload(
        db,
        uid="alice",
        uni_id="dawood-uet",
        storage_path="tenants/dawood-uet/users/alice/vault/notes.pdf",
        size_bytes=1234,
        mime_type="application/pdf",
        file_name="notes.pdf",
    )

    assert result["expiresAtEpoch"] > 0
    quota = db.collection("uploadQuota").document("alice").get().to_dict()
    assert quota["usedBytes"] == 0
    assert quota["pendingBytes"] == 1234
    assert quota["pendingCount"] == 1
    pending = list(db.all("pendingUploads").values())
    assert len(pending) == 1
    assert pending[0]["fileName"] == "notes.pdf"
    assert pending[0]["status"] == "pending"
