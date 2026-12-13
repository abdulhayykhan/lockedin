"""Firestore transaction helper with a direct-write fallback.

Atomic read-modify-write paths (OTP attempts, blob refcounts, upload
quota reservations) must not lose updates when two requests race. In
production the callable runs inside a real Firestore transaction and is
retried on contention. Clients without transaction support (older test
doubles) get an adapter with the same get/set/update/delete surface, so
the logic is written once; that path is best-effort only.
"""

from typing import Any, Callable, TypeVar

T = TypeVar("T")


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
    """
    transaction_factory = getattr(db, "transaction", None)
    if callable(transaction_factory):
        from google.cloud import firestore

        return firestore.transactional(fn)(transaction_factory())
    return fn(_DirectAdapter())
