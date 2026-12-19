"""Firestore transaction helper with a test-fake seam.

Lifecycle transitions that read-then-write (CR approval, deadline
confirm/resolve, invite-link use counts, push/email claims, enrollment)
must be atomic: two concurrent requests must not both win. Real
Firestore runs the callback inside a transaction and retries it on
contention, so callbacks must be pure read/write functions with no
external side effects (no email, no notifications) inside them.

The in-memory test fake exposes ``run_transaction`` with the same
get/set/update/delete surface, so tests exercise the same code path.
Both paths hand the callback a
:class:`app.services.txn.TransactionAdapter`, because the real
Firestore transaction ``get`` returns a generator of snapshots while
callbacks expect the single document snapshot.
"""

from typing import Any, Callable, TypeVar

from app.services.txn import TransactionAdapter

T = TypeVar("T")


def run_transaction(db: Any, fn: Callable[[Any], T]) -> T:
    """Run ``fn(txn)`` atomically and return its result.

    ``txn`` supports ``get(ref)`` returning a snapshot, ``set(ref, data,
    merge=False)``, ``update(ref, data)`` and ``delete(ref)``. All reads
    must happen before writes (a Firestore requirement the fake also
    enforces by buffering writes until commit).
    """
    runner = getattr(db, "run_transaction", None)
    if callable(runner):
        return runner(lambda txn: fn(TransactionAdapter(txn)))
    from firebase_admin import firestore

    @firestore.transactional
    def _run(txn: Any) -> T:
        return fn(TransactionAdapter(txn))

    return _run(db.transaction())
