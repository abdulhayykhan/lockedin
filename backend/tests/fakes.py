"""In-memory stand-ins for Firestore and Cloud Storage used by the backend tests.

Only the subset of the Firestore client API that the app uses is implemented:
collections, documents, subcollections, get/set/update/delete, add, where with
FieldFilter (==, !=, <, <=, >, >=, in, array_contains), order_by, limit, stream,
batches and ArrayUnion/ArrayRemove/Increment/DELETE_FIELD transforms.
"""

import copy
import itertools
from typing import Any, Optional

from app.services import document_store as transforms

_ids = itertools.count(1)


def _auto_id() -> str:
    return f"auto{next(_ids):06d}"


def _apply_transforms(current: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(current)
    for key, value in updates.items():
        if value is transforms.DELETE_FIELD:
            result.pop(key, None)
        elif isinstance(value, transforms.ArrayUnion):
            existing = list(result.get(key) or [])
            for v in value.values:
                if v not in existing:
                    existing.append(v)
            result[key] = existing
        elif isinstance(value, transforms.ArrayRemove):
            result[key] = [v for v in (result.get(key) or []) if v not in value.values]
        elif isinstance(value, transforms.Increment):
            result[key] = (result.get(key) or 0) + value.value
        elif value is transforms.SERVER_TIMESTAMP:
            result[key] = "SERVER_TIMESTAMP"
        else:
            result[key] = copy.deepcopy(value)
    return result


class FakeSnapshot:
    def __init__(self, ref: "FakeDocRef", data: Optional[dict[str, Any]]):
        self.reference = ref
        self.id = ref.id
        self._data = copy.deepcopy(data) if data is not None else None

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> Optional[dict[str, Any]]:
        return copy.deepcopy(self._data) if self._data is not None else None

    def get(self, field: str) -> Any:
        return (self._data or {}).get(field)


class FakeDocRef:
    def __init__(self, db: "FakeFirestore", path: tuple[str, ...]):
        self._db = db
        self.path_tuple = path
        self.id = path[-1]
        self.path = "/".join(path)

    def get(self) -> FakeSnapshot:
        return FakeSnapshot(self, self._db.docs.get(self.path_tuple))

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        base = self._db.docs.get(self.path_tuple, {}) if merge else {}
        self._db.docs[self.path_tuple] = _apply_transforms(base, data)

    def update(self, data: dict[str, Any]) -> None:
        if self.path_tuple not in self._db.docs:
            raise KeyError(f"No document to update: {self.path}")
        self._db.docs[self.path_tuple] = _apply_transforms(self._db.docs[self.path_tuple], data)

    def delete(self) -> None:
        self._db.docs.pop(self.path_tuple, None)

    def collection(self, name: str) -> "FakeCollection":
        return FakeCollection(self._db, self.path_tuple + (name,))


_OPS = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a is not None and a < b,
    "<=": lambda a, b: a is not None and a <= b,
    ">": lambda a, b: a is not None and a > b,
    ">=": lambda a, b: a is not None and a >= b,
    "in": lambda a, b: a in b,
    "not-in": lambda a, b: a not in b,
    "array_contains": lambda a, b: isinstance(a, list) and b in a,
    "array_contains_any": lambda a, b: isinstance(a, list) and any(x in a for x in b),
}


class FakeQuery:
    def __init__(self, db: "FakeFirestore", path: tuple[str, ...], filters=None, orders=None, limit=None, start_after=None):
        self._db = db
        self._path = path
        self._filters = list(filters or [])
        self._orders = list(orders or [])
        self._limit = limit
        self._start_after = start_after

    def _clone(self, **kw) -> "FakeQuery":
        return FakeQuery(
            self._db,
            self._path,
            kw.get("filters", self._filters),
            kw.get("orders", self._orders),
            kw.get("limit", self._limit),
            kw.get("start_after", self._start_after),
        )

    def where(self, field_path=None, op_string=None, value=None, *, filter=None) -> "FakeQuery":
        if filter is not None:
            field_path, op_string, value = filter.field_path, filter.op_string, filter.value
        if op_string not in _OPS:
            raise ValueError(f"Unsupported operator in fake: {op_string}")
        return self._clone(filters=self._filters + [(field_path, op_string, value)])

    def order_by(self, field: str, direction: str = "ASCENDING") -> "FakeQuery":
        return self._clone(orders=self._orders + [(field, direction)])

    def limit(self, count: int) -> "FakeQuery":
        return self._clone(limit=count)

    def start_after(self, cursor) -> "FakeQuery":
        # Cursor is a document id (or snapshot) when ordering by
        # __name__, matching the scheduled-job pagination query.
        value = getattr(cursor, "id", cursor)
        return self._clone(start_after=value)

    def find_nearest(self, vector_field, query_vector, limit, distance_measure=None,
                     distance_result_field=None, distance_threshold=None):
        """Cosine vector search stand-in; raises if db.vector_search_error is set."""
        if getattr(self._db, "vector_search_error", None) is not None:
            raise self._db.vector_search_error
        query_vec = list(query_vector)

        def cosine(vec) -> float:
            vec = list(vec) if isinstance(vec, (list, tuple)) or hasattr(vec, "__iter__") else []
            if not vec or len(vec) != len(query_vec):
                return -1.0
            dot = sum(x * y for x, y in zip(query_vec, vec))
            na = sum(x * x for x in query_vec) ** 0.5
            nb = sum(y * y for y in vec) ** 0.5
            return dot / (na * nb) if na and nb else -1.0

        rows = []
        for path, data in self._db.docs.items():
            if len(path) != len(self._path) + 1 or path[:-1] != self._path:
                continue
            if not all(_OPS[op](data.get(f), v) for f, op, v in self._filters):
                continue
            cos = cosine(data.get(vector_field))
            if cos <= -1.0 and not data.get(vector_field):
                continue
            row = copy.deepcopy(data)
            if distance_result_field:
                row[distance_result_field] = 1.0 - cos
            if distance_threshold is not None and row.get(distance_result_field, 0) > distance_threshold:
                continue
            rows.append((cos, path, row))
        rows.sort(key=lambda r: r[0], reverse=True)
        rows = rows[:limit]
        snapshots = [FakeSnapshot(FakeDocRef(self._db, p), d) for _, p, d in rows]
        return _FakeVectorQuery(snapshots)

    def stream(self):
        rows = []
        for path, data in self._db.docs.items():
            if len(path) != len(self._path) + 1 or path[:-1] != self._path:
                continue
            if all(_OPS[op](data.get(f), v) for f, op, v in self._filters):
                rows.append((path, data))
        for field, direction in reversed(self._orders):
            if field == "__name__":
                rows.sort(
                    key=lambda r: r[0][-1],
                    reverse=str(direction).upper().startswith("DESC"),
                )
            else:
                rows.sort(
                    key=lambda r: (r[1].get(field) is None, r[1].get(field)),
                    reverse=str(direction).upper().startswith("DESC"),
                )
        if self._start_after is not None:
            rows = [r for r in rows if r[0][-1] > str(self._start_after)]
        if self._limit is not None:
            rows = rows[: self._limit]
        return iter(FakeSnapshot(FakeDocRef(self._db, p), d) for p, d in rows)

    def get(self):
        return list(self.stream())


class _FakeVectorQuery:
    def __init__(self, snapshots):
        self._snapshots = snapshots

    def stream(self):
        return iter(self._snapshots)

    def get(self):
        return list(self._snapshots)


class FakeCollection(FakeQuery):
    def __init__(self, db: "FakeFirestore", path: tuple[str, ...]):
        super().__init__(db, path)
        self.id = path[-1]

    def document(self, doc_id: Optional[str] = None) -> FakeDocRef:
        return FakeDocRef(self._db, self._path + (doc_id or _auto_id(),))

    def add(self, data: dict[str, Any]):
        ref = self.document()
        ref.set(data)
        return ("UPDATE_TIME", ref)


class FakeBatch:
    def __init__(self):
        self._ops = []

    def set(self, ref: FakeDocRef, data, merge: bool = False):
        self._ops.append(lambda: ref.set(data, merge=merge))

    def update(self, ref: FakeDocRef, data):
        self._ops.append(lambda: ref.update(data))

    def delete(self, ref: FakeDocRef):
        self._ops.append(ref.delete)

    def commit(self):
        for op in self._ops:
            op()
        self._ops = []


class FakeTransaction:
    """Transaction stand-in: buffered writes applied on _commit.

    Implements the surface google.cloud.firestore.transactional drives
    (_clean_up/_begin/_commit/_rollback, _read_only, _max_attempts, _id)
    plus get/set/update/delete. Reads see committed state plus this
    transaction's own buffered writes; rollback discards the buffer, so
    code that raises inside a transaction does not half-commit in tests
    either.
    """

    _read_only = False
    _max_attempts = 5

    def __init__(self, db: "FakeFirestore"):
        self._db = db
        self._id = None
        self._writes: list = []

    def _clean_up(self):
        self._writes = []

    def _begin(self, retry_id=None):
        self._id = retry_id or _auto_id()
        self._writes = []

    def _apply(self, docs):
        for kind, path, data, merge in self._writes:
            if kind == "delete":
                docs.pop(path, None)
            elif kind == "set":
                base = docs.get(path, {}) if merge else {}
                docs[path] = _apply_transforms(base, data)
            elif kind == "update":
                if path not in docs:
                    raise KeyError(f"No document to update: {'/'.join(path)}")
                docs[path] = _apply_transforms(docs[path], data)

    def _commit(self):
        self._apply(self._db.docs)
        self._writes = []

    def _rollback(self):
        self._writes = []

    def commit(self):
        # Lifecycle fake seam (run_transaction) commits explicitly.
        self._commit()

    def get(self, ref: FakeDocRef):
        # Real google.cloud.firestore Transaction.get returns a generator
        # of snapshots, even for one document. Yield like production so
        # the transaction adapters are exercised on every test; callbacks
        # must never see this generator (see app.services.txn).
        if self._writes:
            raise RuntimeError("Attempted read after write in a transaction.")
        docs = copy.deepcopy(self._db.docs)
        yield FakeSnapshot(ref, docs.get(ref.path_tuple))

    def set(self, ref: FakeDocRef, data, merge: bool = False):
        self._writes.append(("set", ref.path_tuple, copy.deepcopy(data), merge))

    def update(self, ref: FakeDocRef, data):
        self._writes.append(("update", ref.path_tuple, copy.deepcopy(data), False))

    def delete(self, ref: FakeDocRef):
        self._writes.append(("delete", ref.path_tuple, None, False))


class FakeFirestore:
    def __init__(self):
        self.docs: dict[tuple[str, ...], dict[str, Any]] = {}
        # Set to an exception to simulate a missing vector index.
        self.vector_search_error: Exception | None = None

    def collection(self, name: str) -> FakeCollection:
        return FakeCollection(self, (name,))

    def batch(self) -> FakeBatch:
        return FakeBatch()

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self)

    def run_transaction(self, fn):
        txn = FakeTransaction(self)
        try:
            result = fn(txn)
        except Exception:
            txn._rollback()
            raise
        txn.commit()
        return result

    def get_all(self, refs):
        return [ref.get() for ref in refs]

    # Test helpers -------------------------------------------------------
    def all(self, collection: str) -> dict[str, dict[str, Any]]:
        return {p[-1]: d for p, d in self.docs.items() if len(p) == 2 and p[0] == collection}


class FakeStorage:
    """Stands in for app.services.storage (read_bytes / delete_blob)."""

    def __init__(self):
        self.blobs: dict[str, bytes] = {}
        self.deleted: list[str] = []

    def read_bytes(self, path: str, max_bytes: int) -> bytes:
        if path not in self.blobs:
            raise FileNotFoundError(path)
        data = self.blobs[path]
        if len(data) > max_bytes:
            raise ValueError("File is larger than the limit.")
        return data

    def delete_blob(self, path: str) -> None:
        self.deleted.append(path)
        self.blobs.pop(path, None)

    def create_signed_upload_url(self, path: str) -> str:
        return f"https://storage.test/upload/{path}?token=fake"

    def create_signed_download_url(self, path: str, expires_in: int = 300) -> str:
        return f"https://storage.test/download/{path}?token=fake"
