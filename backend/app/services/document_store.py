"""Firestore-shaped document store backed by Supabase Postgres.

lockedin's routers/services were written against a small Firestore surface:
collections/documents/subcollections, FieldFilter queries, order/limit,
batches, transactions and array/increment transforms. Rewriting every call
site into relational tables during the quota outage would have been unsafe,
so this adapter keeps that exact surface while storing documents as JSONB
rows in Supabase Postgres (``public.lockedin_documents``). Reads/writes go
through PostgREST with the server-only secret key; multi-document writes and
optimistic transactions go through the ``lockedin_apply_ops`` RPC, which
locks rows and validates expected versions atomically.

Firebase is no longer used for Auth or data. Only the Firebase Hosting
share-link redirect remains.
"""

from __future__ import annotations

import base64
import copy
import json
import math
import secrets
import string
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Optional

import httpx

from app.config import get_settings


class DocumentNotFound(KeyError):
    pass


class TransactionConflict(RuntimeError):
    pass


@dataclass(frozen=True)
class FieldFilter:
    field_path: str
    op_string: str
    value: Any


class _Transform:
    name = ""

    def encode(self) -> dict[str, Any]:
        return {"__lockedin_transform__": self.name}


class ArrayUnion(_Transform):
    name = "array_union"

    def __init__(self, values: Iterable[Any]):
        self.values = list(values)

    def encode(self) -> dict[str, Any]:
        return {"__lockedin_transform__": self.name, "values": _encode(self.values)}


class ArrayRemove(_Transform):
    name = "array_remove"

    def __init__(self, values: Iterable[Any]):
        self.values = list(values)

    def encode(self) -> dict[str, Any]:
        return {"__lockedin_transform__": self.name, "values": _encode(self.values)}


class Increment(_Transform):
    name = "increment"

    def __init__(self, value: float | int):
        self.value = value

    def encode(self) -> dict[str, Any]:
        return {"__lockedin_transform__": self.name, "value": self.value}


class _DeleteField(_Transform):
    name = "delete_field"


class _ServerTimestamp(_Transform):
    name = "server_timestamp"


DELETE_FIELD = _DeleteField()
SERVER_TIMESTAMP = _ServerTimestamp()


class QueryDirection:
    ASCENDING = "ASCENDING"
    DESCENDING = "DESCENDING"


class _QueryNamespace:
    ASCENDING = "ASCENDING"
    DESCENDING = "DESCENDING"


def _encode(value: Any) -> Any:
    if isinstance(value, _Transform):
        return value.encode()
    if isinstance(value, dict):
        return {str(k): _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return [_encode(v) for v in value]
    if isinstance(value, datetime):
        return {"__lockedin_type__": "datetime", "value": value.astimezone(timezone.utc).isoformat()}
    if isinstance(value, date):
        return {"__lockedin_type__": "date", "value": value.isoformat()}
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return {"__lockedin_type__": "bytes", "value": base64.b64encode(value).decode()}
    # Vector-like objects from the old Firestore SDK / embedding code.
    if hasattr(value, "tolist"):
        return _encode(value.tolist())
    return value


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        kind = value.get("__lockedin_type__")
        if kind == "datetime":
            try:
                return datetime.fromisoformat(str(value.get("value")).replace("Z", "+00:00"))
            except ValueError:
                return value.get("value")
        if kind == "date":
            try:
                return date.fromisoformat(str(value.get("value")))
            except ValueError:
                return value.get("value")
        if kind == "bytes":
            return base64.b64decode(str(value.get("value") or ""))
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _auto_id() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(20))


def _field_value(data: dict[str, Any], field: str) -> Any:
    current: Any = data
    for part in field.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current



def _comparison_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat() if value.tzinfo else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _sort_value(value: Any) -> tuple[int, float, str]:
    value = _comparison_value(value)
    if isinstance(value, bool):
        return (0, float(value), "")
    if isinstance(value, (int, float, Decimal)):
        return (0, float(value), "")
    if isinstance(value, str):
        return (1, 0.0, value)
    return (2, 0.0, json.dumps(_encode(value), sort_keys=True, default=str))


def _compare(op: str, left: Any, right: Any) -> bool:
    if op in {"<", "<=", ">", ">="}:
        left, right = _comparison_value(left), _comparison_value(right)
        if left is None or right is None:
            return False
        try:
            return _OPS[op](left, right)
        except TypeError:
            return _OPS[op](_sort_value(left), _sort_value(right))
    return _OPS[op](left, right)


_OPS = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a is not None and b is not None and a < b,
    "<=": lambda a, b: a is not None and b is not None and a <= b,
    ">": lambda a, b: a is not None and b is not None and a > b,
    ">=": lambda a, b: a is not None and b is not None and a >= b,
    "in": lambda a, b: a in b,
    "not-in": lambda a, b: a not in b,
    "array_contains": lambda a, b: isinstance(a, list) and b in a,
    "array_contains_any": lambda a, b: isinstance(a, list) and any(x in a for x in b),
}


class Snapshot:
    def __init__(self, ref: "DocRef", data: Optional[dict[str, Any]], version: Optional[int] = None):
        self.reference = ref
        self.id = ref.id
        self._data = copy.deepcopy(data) if data is not None else None
        self.version = version

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> Optional[dict[str, Any]]:
        return copy.deepcopy(self._data) if self._data is not None else None

    def get(self, field: str) -> Any:
        return _field_value(self._data or {}, field)


class DocRef:
    def __init__(self, client: "SupabaseDocumentClient", path: tuple[str, ...]):
        self._client = client
        self.path_tuple = path
        self.id = path[-1]
        self.path = "/".join(path)

    @property
    def parent(self) -> "Collection":
        return Collection(self._client, self.path_tuple[:-1])

    def collection(self, name: str) -> "Collection":
        return Collection(self._client, self.path_tuple + (name,))

    def get(self) -> Snapshot:
        return self._client._get_doc(self)

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        self._client._apply_ops([self._client._op("set", self, data, merge=merge)])

    def update(self, data: dict[str, Any]) -> None:
        self._client._apply_ops([self._client._op("update", self, data)])

    def delete(self) -> None:
        self._client._apply_ops([self._client._op("delete", self, {})])


class _CountQuery:
    def __init__(self, query: "Query"):
        self._query = query

    def get(self):
        return [[_CountResult(len(self._query.get()))]]


@dataclass
class _CountResult:
    value: int


class Query:
    Query = _QueryNamespace

    def __init__(self, client, path, filters=None, orders=None, limit_count=None, start_after=None):
        self._client = client
        self._path = path
        self._filters = list(filters or [])
        self._orders = list(orders or [])
        self._limit = limit_count
        self._start_after = start_after

    def _clone(self, **kw) -> "Query":
        return Query(
            self._client,
            self._path,
            kw.get("filters", self._filters),
            kw.get("orders", self._orders),
            kw.get("limit_count", self._limit),
            kw.get("start_after", self._start_after),
        )

    def where(self, field_path=None, op_string=None, value=None, *, filter=None) -> "Query":
        if filter is not None:
            field_path, op_string, value = filter.field_path, filter.op_string, filter.value
        if op_string not in _OPS:
            raise ValueError(f"Unsupported operator: {op_string}")
        return self._clone(filters=self._filters + [(field_path, op_string, value)])

    def order_by(self, field: str, direction: str = "ASCENDING") -> "Query":
        return self._clone(orders=self._orders + [(field, direction)])

    def limit(self, count: int) -> "Query":
        return self._clone(limit_count=count)

    def start_after(self, cursor) -> "Query":
        return self._clone(start_after=getattr(cursor, "id", cursor))

    def count(self) -> _CountQuery:
        return _CountQuery(self)

    def _rows(self) -> list[Snapshot]:
        rows = self._client._list_collection(self._path, self._filters)
        filtered = []
        for snap in rows:
            data = snap.to_dict() or {}
            if all(_compare(op, _field_value(data, field), value) for field, op, value in self._filters):
                filtered.append(snap)
        for field, direction in reversed(self._orders):
            reverse = str(direction).upper().startswith("DESC")
            if field == "__name__":
                filtered.sort(key=lambda s: s.id, reverse=reverse)
            else:
                filtered.sort(
                    key=lambda s: (
                        _field_value(s.to_dict() or {}, field) is None,
                        _sort_value(_field_value(s.to_dict() or {}, field)),
                    ),
                    reverse=reverse,
                )
        if self._start_after is not None:
            filtered = [s for s in filtered if s.id > str(self._start_after)]
        if self._limit is not None:
            filtered = filtered[: self._limit]
        return filtered

    def stream(self):
        return iter(self._rows())

    def get(self):
        return self._rows()

    def find_nearest(self, vector_field, query_vector, limit, distance_measure=None,
                     distance_result_field=None, distance_threshold=None):
        query_vec = [float(x) for x in list(query_vector)]

        def cosine(vec) -> float:
            if not isinstance(vec, (list, tuple)) or len(vec) != len(query_vec):
                return -1.0
            dot = sum(x * float(y) for x, y in zip(query_vec, vec))
            na = math.sqrt(sum(x * x for x in query_vec))
            nb = math.sqrt(sum(float(y) * float(y) for y in vec))
            return dot / (na * nb) if na and nb else -1.0

        rows = []
        for snap in self._client._list_collection(self._path, self._filters):
            data = snap.to_dict() or {}
            if not all(_compare(op, _field_value(data, f), v) for f, op, v in self._filters):
                continue
            cos = cosine(data.get(vector_field))
            if cos <= -1.0 and not data.get(vector_field):
                continue
            distance = 1.0 - cos
            if distance_result_field:
                data[distance_result_field] = distance
            if distance_threshold is not None and distance > distance_threshold:
                continue
            rows.append((cos, Snapshot(snap.reference, data, snap.version)))
        rows.sort(key=lambda r: r[0], reverse=True)
        return _VectorResult([snap for _, snap in rows[:limit]])


class _VectorResult:
    def __init__(self, snapshots):
        self._snapshots = snapshots

    def stream(self):
        return iter(self._snapshots)

    def get(self):
        return list(self._snapshots)


class Collection(Query):
    def __init__(self, client, path):
        super().__init__(client, path)
        self.id = path[-1]

    def document(self, doc_id: Optional[str] = None) -> DocRef:
        return DocRef(self._client, self._path + (str(doc_id) if doc_id else _auto_id(),))

    def add(self, data: dict[str, Any]):
        ref = self.document()
        ref.set(data)
        return ("UPDATE_TIME", ref)


class Batch:
    def __init__(self, client):
        self._client = client
        self._ops: list[dict[str, Any]] = []

    def set(self, ref: DocRef, data, merge: bool = False):
        self._ops.append(self._client._op("set", ref, data, merge=merge))

    def update(self, ref: DocRef, data):
        self._ops.append(self._client._op("update", ref, data))

    def delete(self, ref: DocRef):
        self._ops.append(self._client._op("delete", ref, {}))

    def commit(self):
        if self._ops:
            self._client._apply_ops(self._ops)
        self._ops = []


class Transaction:
    """Optimistic transaction: buffered writes, version-checked commit."""

    def __init__(self, client):
        self._client = client
        self._expected: dict[str, Optional[int]] = {}
        self._ops: list[dict[str, Any]] = []
        self._wrote = False

    def get(self, ref: DocRef) -> Snapshot:
        if self._wrote:
            raise RuntimeError("Attempted read after write in a transaction.")
        snap = self._client._get_doc(ref)
        self._expected[ref.path] = snap.version if snap.exists else None
        return snap

    def set(self, ref: DocRef, data, merge: bool = False):
        self._wrote = True
        self._ops.append(self._client._op("set", ref, data, merge=merge))

    def update(self, ref: DocRef, data):
        self._wrote = True
        self._ops.append(self._client._op("update", ref, data))

    def delete(self, ref: DocRef):
        self._wrote = True
        self._ops.append(self._client._op("delete", ref, {}))

    def commit(self):
        if self._ops:
            self._client._apply_ops(self._ops, expected=self._expected)
        self._ops = []


class SupabaseDocumentClient:
    """PostgREST-backed document client (service-role key, server only)."""

    Query = _QueryNamespace
    ArrayUnion = ArrayUnion
    ArrayRemove = ArrayRemove
    Increment = Increment
    DELETE_FIELD = DELETE_FIELD
    SERVER_TIMESTAMP = SERVER_TIMESTAMP

    def __init__(self, base_url: str | None = None, service_key: str | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.supabase_url).rstrip("/")
        self.service_key = service_key or settings.supabase_service_role_key
        if not self.base_url or not self.service_key:
            raise RuntimeError("Supabase data store is not configured (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY).")
        self._http = httpx.Client(
            base_url=f"{self.base_url}/rest/v1",
            headers={
                "apikey": self.service_key,
                "Authorization": f"Bearer {self.service_key}",
                "Content-Type": "application/json",
            },
            timeout=30.0,
        )

    def collection(self, name: str) -> Collection:
        return Collection(self, (name,))

    def batch(self) -> Batch:
        return Batch(self)

    def transaction(self) -> Transaction:
        return Transaction(self)

    def run_transaction(self, fn):
        last_error: Exception | None = None
        for _ in range(5):
            txn = Transaction(self)
            result = fn(txn)
            try:
                txn.commit()
                return result
            except TransactionConflict as exc:
                last_error = exc
                continue
        raise TransactionConflict("Transaction kept conflicting; please retry.") from last_error

    def get_all(self, refs):
        refs = list(refs)
        found: dict[str, Snapshot] = {}
        for start in range(0, len(refs), 100):
            chunk = refs[start:start + 100]
            quoted = ",".join(
                '"' + ref.path.replace('\\', '\\\\').replace('"', '\\"') + '"'
                for ref in chunk
            )
            rows = self._request(
                "GET",
                "/lockedin_documents",
                params={"path": f"in.({quoted})", "select": "path,data,version"},
            ) or []
            by_path = {row["path"]: row for row in rows}
            for ref in chunk:
                row = by_path.get(ref.path)
                if row:
                    found[ref.path] = Snapshot(ref, _decode(row.get("data") or {}), row.get("version"))
        return [found.get(ref.path) or Snapshot(ref, None, None) for ref in refs]

    # -- transport -----------------------------------------------------
    def _request(self, method: str, path: str, **kwargs):
        response = self._http.request(method, path, **kwargs)
        if response.status_code >= 400:
            if "lockedin_not_found:" in response.text:
                raise DocumentNotFound("No document to update.")
            if "lockedin_bad_op:" in response.text:
                raise RuntimeError("Supabase data store rejected an invalid write.")
            raise RuntimeError(f"Supabase data store error ({response.status_code}): {response.text[:300]}")
        if not response.content:
            return None
        return response.json()

    def _op(self, kind: str, ref: DocRef, data: dict[str, Any], merge: bool = False) -> dict[str, Any]:
        return {
            "kind": kind,
            "path": ref.path,
            "collection_path": "/".join(ref.path_tuple[:-1]),
            "doc_id": ref.id,
            "data": _encode(data or {}),
            "merge": merge,
        }

    def _apply_ops(self, ops: list[dict[str, Any]], expected: dict[str, Optional[int]] | None = None) -> None:
        result = self._request(
            "POST",
            "/rpc/lockedin_apply_ops",
            json={"ops": ops, "expected": expected or {}},
        )
        if isinstance(result, dict) and not result.get("ok", True):
            if result.get("error") == "conflict":
                raise TransactionConflict(f"Document changed concurrently: {result.get('path')}")
            if result.get("error") == "not_found":
                raise DocumentNotFound(f"No document to update: {result.get('path')}")
            raise RuntimeError(f"Supabase data store rejected write: {result}")

    def _get_doc(self, ref: DocRef) -> Snapshot:
        rows = self._request(
            "GET",
            "/lockedin_documents",
            params={"path": f"eq.{ref.path}", "select": "path,data,version", "limit": "1"},
        ) or []
        if not rows:
            return Snapshot(ref, None, None)
        row = rows[0]
        return Snapshot(ref, _decode(row.get("data") or {}), row.get("version"))

    def _list_collection(self, path: tuple[str, ...], filters=None) -> list[Snapshot]:
        params: dict[str, str] = {
            "collection_path": f"eq.{'/'.join(path)}",
            "select": "path,doc_id,data,version",
            "order": "doc_id.asc",
        }
        # Push simple equality / array-contains filters into Postgres so
        # large collections (chunks, agentRuns) are not shipped whole.
        for field, op, value in filters or []:
            if "." in field or not isinstance(value, (str, int, float, bool)):
                continue
            if op == "==":
                rendered = str(value).lower() if isinstance(value, bool) else str(value)
                params[f"data->>{field}"] = f"eq.{rendered}"
            elif op == "array_contains":
                params[f"data->{field}"] = "cs." + json.dumps([value], separators=(",", ":"))
        rows = []
        page_size = 1000
        offset = 0
        while True:
            page_params = {**params, "limit": str(page_size), "offset": str(offset)}
            page = self._request("GET", "/lockedin_documents", params=page_params) or []
            rows.extend(page)
            if len(page) < page_size:
                break
            offset += page_size
        snapshots = []
        for row in rows:
            ref = DocRef(self, path + (row["doc_id"],))
            snapshots.append(Snapshot(ref, _decode(row.get("data") or {}), row.get("version")))
        return snapshots


_CLIENT: SupabaseDocumentClient | None = None


def get_document_client() -> SupabaseDocumentClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = SupabaseDocumentClient()
    return _CLIENT
