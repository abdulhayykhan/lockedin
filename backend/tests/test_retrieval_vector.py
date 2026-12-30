"""Firestore vector search retrieval: ordering, visibility, and fallback."""

import asyncio

import pytest

from app.services import embeddings, retrieval
from tests.fakes import FakeFirestore

QUERY_VEC = [1.0, 0.0, 0.0]


def _item(db, item_id, *, uid="me", uni="fast-nuces", visibility="private", section=None, title=None):
    db.collection("vaultItems").document(item_id).set(
        {
            "uid": uid,
            "uniId": uni,
            "visibility": visibility,
            "sectionId": section,
            "title": title or item_id,
            "courseId": "CS2001",
            "week": 5,
        }
    )


def _chunk(db, chunk_id, item_id, *, uid="me", uni="fast-nuces", vec, text):
    db.collection("chunks").document(chunk_id).set(
        {
            "uid": uid,
            "uniId": uni,
            "itemId": item_id,
            "courseId": "CS2001",
            "week": 5,
            "text": text,
            "embedding": vec,
        }
    )


@pytest.fixture
def vector_db(monkeypatch):
    async def fake_embed(texts, task_type="RETRIEVAL_DOCUMENT", **_kwargs):
        return [QUERY_VEC for _ in texts]

    monkeypatch.setattr(embeddings, "embed_texts", fake_embed)
    return FakeFirestore()


def _retrieve(db, **kw):
    defaults = dict(uid="me", uni_id="fast-nuces", section_ids=["sec-a"], query="avl rotations", limit=2)
    defaults.update(kw)
    return asyncio.run(retrieval.retrieve_study_context(db, **defaults))


def test_vector_search_returns_nearest_first(vector_db):
    _item(vector_db, "own")
    _chunk(vector_db, "c_far", "own", vec=[0.0, 1.0, 0.0], text="unrelated far passage")
    _chunk(vector_db, "c_near", "own", vec=[1.0, 0.0, 0.0], text="avl rotations nearest passage")
    _chunk(vector_db, "c_mid", "own", vec=[0.8, 0.6, 0.0], text="avl rotations middle passage")

    results = _retrieve(vector_db)

    assert [r["text"] for r in results] == [
        "avl rotations nearest passage",
        "avl rotations middle passage",
    ]
    assert results[0]["itemId"] == "own"
    assert results[0]["title"] == "own"


def test_vector_search_never_leaks_private_or_other_tenant_chunks(vector_db):
    _item(vector_db, "own")
    _chunk(vector_db, "c_own", "own", vec=[0.9, 0.1, 0.0], text="avl rotations own passage")
    # Nearest of all, but another student's private item in the same university.
    _item(vector_db, "other_private", uid="someone-else")
    _chunk(vector_db, "c_private", "other_private", uid="someone-else",
           vec=[1.0, 0.0, 0.0], text="avl rotations private secret")
    # Shared, but in a different university.
    _item(vector_db, "other_uni", uid="someone-else", uni="ned-uet", visibility="public")
    _chunk(vector_db, "c_uni", "other_uni", uid="someone-else", uni="ned-uet",
           vec=[1.0, 0.0, 0.0], text="avl rotations other university")
    # Section-shared with my section and university-shared: both accessible.
    _item(vector_db, "section_item", uid="classmate", visibility="section", section="sec-a")
    _chunk(vector_db, "c_section", "section_item", uid="classmate",
           vec=[0.85, 0.2, 0.0], text="avl rotations section passage")
    _item(vector_db, "uni_item", uid="classmate", visibility="university")
    _chunk(vector_db, "c_uni_shared", "uni_item", uid="classmate",
           vec=[0.7, 0.3, 0.0], text="avl rotations university passage")
    # Section-shared with a section I am not in: not accessible.
    _item(vector_db, "other_section", uid="classmate", visibility="section", section="sec-b")
    _chunk(vector_db, "c_other_section", "other_section", uid="classmate",
           vec=[1.0, 0.0, 0.0], text="avl rotations other section secret")

    results = _retrieve(vector_db, limit=3)
    texts = [r["text"] for r in results]

    assert "avl rotations private secret" not in texts
    assert "avl rotations other university" not in texts
    assert "avl rotations other section secret" not in texts
    assert set(texts) == {
        "avl rotations own passage",
        "avl rotations section passage",
        "avl rotations university passage",
    }


def test_fallback_to_in_memory_when_vector_index_missing(vector_db):
    vector_db.vector_search_error = RuntimeError("vector index not found")
    _item(vector_db, "own")
    _chunk(vector_db, "c_far", "own", vec=[0.0, 1.0, 0.0], text="unrelated far passage")
    _chunk(vector_db, "c_near", "own", vec=[1.0, 0.0, 0.0], text="avl rotations nearest passage")

    results = _retrieve(vector_db)

    assert results[0]["text"] == "avl rotations nearest passage"
    assert len(results) == 2


def test_fallback_when_vector_results_mostly_inaccessible(vector_db):
    # Nearest chunks are all private to others; accessible material is deeper.
    _item(vector_db, "own")
    _chunk(vector_db, "c_own", "own", vec=[0.0, 1.0, 0.0], text="avl rotations own deep passage")
    for i in range(70):
        _item(vector_db, f"private_{i}", uid="someone-else")
        _chunk(vector_db, f"c_private_{i}", f"private_{i}", uid="someone-else",
               vec=[1.0, 0.0, 0.0], text=f"avl rotations private {i}")

    results = _retrieve(vector_db, limit=1)

    assert [r["text"] for r in results] == ["avl rotations own deep passage"]
