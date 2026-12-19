"""Firestore transaction helper with a direct-write fallback.

Atomic read-modify-write paths (OTP attempts, blob refcounts, upload
quota reservations) must not lose updates when two requests race. In
production the callable runs inside a real Firestore transaction and is
retried on contention. Clients without transaction support (older test
doubles) get an adapter with the same get/set/update/delete surface, so
the logic is written once; that path is best-effort only.
"""

from collections.abc import Iterator
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class TransactionAdapter:
    """Normalize a Firestore transaction to the surface callbacks expect.

    The real ``google.cloud.firestore`` transaction ``get`` method returns
    a generator of snapshots, even for a single document reference.
    Callbacks throughout the app read one document and expect that
    document's snapshot (``.exists`` / ``.to_dict()``), so unwrap the
    first yielded snapshot here, once, instead of at every call site.
    Test doubles that already return a snapshot pass through unchanged.
    """

    def __init__(self, transaction: Any):
        self._transaction = transaction

    def get(self, ref: Any) -> Any:
        result = self._transaction.get(ref)
        if isinstance(result, Iterator):
            try:
                return next(result)
            except StopIteration as exc:
                raise RuntimeError(
                    "Firestore transaction returned no snapshot for a document read"
                ) from exc
        return result

    def set(self, ref: Any, data: dict[str, Any], merge: bool = False) -> None:
        self._transaction.set(ref, data, merge=merge)

    def update(self, ref: Any, data: dict[str, Any]) -> None:
        self._transaction.update(ref, data)

    def delete(self, ref: Any) -> None:
        self._transaction.delete(ref)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._transaction, name)


class _DirectAdapter:
    """Transaction-shaped adapter that writes immediately."""

    def get(self, ref: Any) -> Any:
        return ref.get()

    def set(self, ref: Any, data: dict[str, Any], merge: bool = False) -> None:
        ref.set(data, merge=merge)

    def update(self, ref: Any, data: dict[str, Any]) -> None:
        ref.update(data)

    def delete(self, ref: Any) -> None:
        ref.delete()


def run_transaction(db: Any, fn: Callable[[Any], T]) -> T:
    """Run ``fn(transaction)`` atomically when the client supports it.

    ``fn`` may run more than once under contention, so it must only read
    and write through the transaction object and must not perform side
    effects (emails, storage deletes, HTTP errors that depend on a write
    having committed). Return an outcome value and act on it afterwards.
    The transaction passed to ``fn`` is a :class:`TransactionAdapter`, so
    ``txn.get(ref)`` returns a snapshot, not Firestore's raw generator.
    """
    transaction_factory = getattr(db, "transaction", None)
    if callable(transaction_factory):
        from google.cloud import firestore

        @firestore.transactional
        def _run(txn: Any) -> T:
            return fn(TransactionAdapter(txn))

        return _run(transaction_factory())
    return fn(_DirectAdapter())
