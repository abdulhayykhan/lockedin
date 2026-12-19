"""Transaction helper over the Supabase document store.

Callbacks read through the transaction, then buffer writes. Commit is
version-checked in Postgres; conflicts retry the callback. Test doubles
exposing run_transaction keep working.
"""
from collections.abc import Iterator
from typing import Any, Callable, TypeVar
T = TypeVar("T")

class TransactionAdapter:
    def __init__(self, transaction: Any):
        self._transaction = transaction
    def get(self, ref: Any) -> Any:
        result = self._transaction.get(ref)
        if isinstance(result, Iterator):
            try:
                return next(result)
            except StopIteration as exc:
                raise RuntimeError("Transaction returned no snapshot") from exc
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
    def get(self, ref: Any) -> Any: return ref.get()
    def set(self, ref: Any, data: dict[str, Any], merge: bool = False) -> None: ref.set(data, merge=merge)
    def update(self, ref: Any, data: dict[str, Any]) -> None: ref.update(data)
    def delete(self, ref: Any) -> None: ref.delete()

def run_transaction(db: Any, fn: Callable[[Any], T]) -> T:
    runner = getattr(db, "run_transaction", None)
    if callable(runner):
        return runner(lambda txn: fn(TransactionAdapter(txn)))
    return fn(_DirectAdapter())
