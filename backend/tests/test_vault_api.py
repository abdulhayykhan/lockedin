"""API tests for the vault ingest chain, listing, moving, deleting, the run log and Undo."""

from app.services.text_extract import PPTX_MIME
from tests.conftest import UNI, auth
from tests.pdf_fixture import make_pdf

VAULT_PREFIX = f"tenants/{UNI}/users/alice/vault/"


def upload(fake_storage, name="lecture9.pdf", data=None, mime="application/pdf"):
    path = f"{VAULT_PREFIX}item1/{name}"
    fake_storage.blobs[path] = data if data is not None else make_pdf("Lecture 9 AVL trees rotations")
    return {"kind": "file", "storagePath": path, "fileName": name, "mimeType": mime, "sizeBytes": 1000}


def runs_by_agent(db):
    return {r["agent"]: r for r in db.all("agentRuns").values()}


# ----------------------------------------------------------------- ingest


def test_ingest_pdf_runs_full_chain(client, db, fake_storage, stubs):
    res = client.post("/api/vault/ingest", json=upload(fake_storage), headers=auth("alice"))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["filedIn"] == "CS2001 Data Structures › Week 5"
    assert body["agents"] == ["Organizer", "Lecture Digest"]
    assert stubs.calls == ["organizer", "lecture_digest", "embed"]

    item = db.all("vaultItems")[body["item"]["id"]]
    assert item["uid"] == "alice" and item["uniId"] == UNI
    assert item["courseId"] == "CS2001" and item["week"] == 5 and item["semester"] == 3
    assert item["title"] == "Lecture 9 - AVL Trees" and item["category"] == "lecture"
    assert item["visibility"] == "private" and item["status"] == "ready"
    assert item["summary"] and item["flashcards"][0]["question"] == "What is an AVL tree?"
    assert item["filedBy"] == "organizer"

    chunks = db.all("chunks")
    assert item["chunkCount"] == len(chunks) >= 1
    chunk = next(iter(chunks.values()))
    assert chunk["itemId"] == body["item"]["id"] and chunk["uid"] == "alice" and chunk["uniId"] == UNI
    assert chunk["courseId"] == "CS2001" and "AVL" in chunk["text"]
    assert list(chunk["embedding"]) == [0.1, 0.2, 0.3]

    runs = runs_by_agent(db)
    assert set(runs) == {"Orchestrator", "Organizer", "Lecture Digest"}
    assert runs["Organizer"]["undoable"] is True
    assert runs["Organizer"]["parentRunId"] == body["orchestratorRunId"]
    assert body["undoRunId"] == next(k for k, v in db.all("agentRuns").items() if v["agent"] == "Organizer")
    assert "indexed" in runs["Orchestrator"]["outputSummary"]
    # Chunk text never leaks into the response.
    assert "text" not in body["item"] or body["item"]["text"] is None


def test_upload_into_folder_keeps_student_choice_and_is_not_undoable(client, db, fake_storage, stubs):
    payload = {**upload(fake_storage), "courseId": "CS2005", "week": 2}
    body = client.post("/api/vault/ingest", json=payload, headers=auth("alice")).json()
    assert body["filedIn"] == "CS2005 Database Systems › Week 2"
    assert body["undoRunId"] is None
    item = db.all("vaultItems")[body["item"]["id"]]
    assert item["filedBy"] == "user" and item["title"] == "Lecture 9 - AVL Trees"


def test_outline_runs_outline_parser_not_digest(client, db, fake_storage, stubs):
    stubs.organizer = stubs.organizer.model_copy(update={"category": "outline", "week": None})
    body = client.post("/api/vault/ingest", json=upload(fake_storage, "outline.pdf"), headers=auth("alice")).json()
    assert body["agents"] == ["Organizer", "Outline Parser"]
    assert "lecture_digest" not in stubs.calls
    item = db.all("vaultItems")[body["item"]["id"]]
    assert item["outline"]["assessments"][0]["title"] == "Midterm"
    assert body["filedIn"] == "CS2001 Data Structures"


def test_pptx_is_sent_as_text_and_indexed(client, db, fake_storage, stubs):
    from pptx import Presentation

    import io
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Graph BFS and DFS"
    buf = io.BytesIO()
    prs.save(buf)
    body = client.post(
        "/api/vault/ingest", json=upload(fake_storage, "graphs.pptx", buf.getvalue(), PPTX_MIME), headers=auth("alice")
    ).json()
    assert any("Graph BFS" in c["text"] for c in db.all("chunks").values())
    assert body["item"]["status"] == "ready"


def test_note_and_link_ingest(client, db, stubs):
    note = client.post(
        "/api/vault/ingest", json={"kind": "note", "text": "Hash tables use buckets."}, headers=auth("alice")
    )
    assert note.status_code == 200
    assert db.all("vaultItems")[note.json()["item"]["id"]]["text"] == "Hash tables use buckets."

    stubs.organizer = stubs.organizer.model_copy(update={"category": "reading"})
    link = client.post(
        "/api/vault/ingest",
        json={"kind": "link", "url": "https://visualgo.net/en/bst", "title": "VisuAlgo BST"},
        headers=auth("alice"),
    )
    assert link.status_code == 200
    item = db.all("vaultItems")[link.json()["item"]["id"]]
    assert item["url"] == "https://visualgo.net/en/bst" and item["kind"] == "link"


def test_organizer_failure_queues_item_for_retry(client, db, fake_storage, stubs):
    from app.services.gemini import GeminiUnavailableError

    stubs.organizer_error = GeminiUnavailableError("no key")
    body = client.post("/api/vault/ingest", json=upload(fake_storage), headers=auth("alice")).json()
    assert body["filedIn"] == "Unsorted" and body["agents"] == []
    item = db.all("vaultItems")[body["item"]["id"]]
    assert item["status"] == "queued_retry" and item["title"] == "lecture9"
    assert item["ingestRetry"]["attempts"] == 1 and item["ingestRetry"]["nextRetryAt"]
    runs = runs_by_agent(db)
    assert runs["Organizer"]["status"] == "failed" and runs["Organizer"]["undoable"] is False
    assert runs["Orchestrator"]["status"] == "failed"
    assert "lecture_digest" not in stubs.calls
    # Text is still indexed for search.
    assert item["chunkCount"] >= 1


def test_embedding_failure_does_not_lose_item(client, db, fake_storage, stubs):
    stubs.embed_error = RuntimeError("quota")
    body = client.post("/api/vault/ingest", json=upload(fake_storage), headers=auth("alice")).json()
    item = db.all("vaultItems")[body["item"]["id"]]
    # Indexing failure must not park a ready-but-unsearchable item forever:
    # it queues for retry so search/tutor retrieval eventually works.
    assert item["status"] == "queued_retry" and item["chunkCount"] == 0
    assert db.all("ingestRetryQueue")[body["item"]["id"]]["status"] == "queued"
    assert "search indexing failed" in runs_by_agent(db)["Orchestrator"]["outputSummary"]


def test_organizer_cannot_file_into_unenrolled_course(client, db, fake_storage, stubs):
    stubs.organizer = stubs.organizer.model_copy(update={"courseId": "CS9999"})
    body = client.post("/api/vault/ingest", json=upload(fake_storage), headers=auth("alice")).json()
    assert body["item"]["courseId"] is None and body["filedIn"] == "Unsorted"


def test_rejects_path_outside_own_vault(client, fake_storage, stubs):
    for path in (
        f"tenants/{UNI}/users/bob/vault/x/a.pdf",
        "tenants/ned-uet/users/alice/vault/x/a.pdf",
        f"{VAULT_PREFIX}../../bob/vault/a.pdf",
        VAULT_PREFIX,
    ):
        payload = {"kind": "file", "storagePath": path, "fileName": "a.pdf", "mimeType": "application/pdf"}
        res = client.post("/api/vault/ingest", json=payload, headers=auth("alice"))
        assert res.status_code == 403, path
    assert stubs.calls == []


def test_rejects_oversized_and_missing_files(client, db, fake_storage, stubs):
    too_big = {**upload(fake_storage), "sizeBytes": 50 * 1024 * 1024}
    assert client.post("/api/vault/ingest", json=too_big, headers=auth("alice")).status_code == 413
    missing = {**upload(fake_storage), "storagePath": f"{VAULT_PREFIX}nope/a.pdf"}
    assert client.post("/api/vault/ingest", json=missing, headers=auth("alice")).status_code == 400
    assert db.all("vaultItems") == {}


def test_rejects_unenrolled_folder_and_requires_auth_and_onboarding(client, db, fake_storage, stubs):
    bad = {"kind": "note", "text": "x", "courseId": "CS2005"}
    assert client.post("/api/vault/ingest", json=bad, headers=auth("bob")).status_code == 400
    assert db.all("vaultItems") == {}
    assert client.post("/api/vault/ingest", json=upload(fake_storage)).status_code == 401
    db.collection("users").document("dave").set({"uid": "dave", "uniId": UNI, "onboarded": False})
    note = {"kind": "note", "text": "x"}
    assert client.post("/api/vault/ingest", json=note, headers=auth("dave")).status_code == 403


# ----------------------------------------------------------------- list / move / delete


def _ingest(client, fake_storage, uid="alice"):
    return client.post("/api/vault/ingest", json=upload(fake_storage), headers=auth(uid)).json()


def test_list_returns_only_own_items_and_courses(client, db, fake_storage, stubs):
    _ingest(client, fake_storage)
    client.post("/api/vault/ingest", json={"kind": "note", "text": "bob note"}, headers=auth("bob"))
    alice = client.get("/api/vault/items", headers=auth("alice")).json()
    assert len(alice["items"]) == 1 and alice["items"][0]["uid"] == "alice"
    assert [c["id"] for c in alice["courses"]] == ["CS2001", "CS2005"]
    assert alice["semester"] == 3
    bob = client.get("/api/vault/items", headers=auth("bob")).json()
    assert len(bob["items"]) == 1 and bob["items"][0]["uid"] == "bob"


def test_move_updates_item_and_chunks(client, db, fake_storage, stubs):
    item_id = _ingest(client, fake_storage)["item"]["id"]
    res = client.patch(
        f"/api/vault/items/{item_id}", json={"courseId": "CS2005", "week": 7, "title": "Renamed"}, headers=auth("alice")
    )
    assert res.status_code == 200
    assert res.json()["filedIn"] == "CS2005 Database Systems › Week 7"
    item = db.all("vaultItems")[item_id]
    assert item["title"] == "Renamed" and item["filedBy"] == "user"
    assert all(c["courseId"] == "CS2005" and c["week"] == 7 for c in db.all("chunks").values())

    unsorted = client.patch(f"/api/vault/items/{item_id}", json={"courseId": None}, headers=auth("alice"))
    assert unsorted.json()["filedIn"] == "Unsorted"


def test_move_validation_and_ownership(client, db, fake_storage, stubs):
    item_id = _ingest(client, fake_storage)["item"]["id"]
    assert client.patch(f"/api/vault/items/{item_id}", json={"courseId": "CS2001"}, headers=auth("bob")).status_code == 404
    assert client.patch(f"/api/vault/items/{item_id}", json={"courseId": "CS9999"}, headers=auth("alice")).status_code == 400
    assert client.patch(f"/api/vault/items/{item_id}", json={"week": 0}, headers=auth("alice")).status_code == 422
    assert client.patch(f"/api/vault/items/{item_id}", json={"title": "   "}, headers=auth("alice")).status_code == 400


def test_delete_removes_item_chunks_and_file(client, db, fake_storage, stubs):
    body = _ingest(client, fake_storage)
    item_id = body["item"]["id"]
    assert client.delete(f"/api/vault/items/{item_id}", headers=auth("bob")).status_code == 404
    assert client.delete(f"/api/vault/items/{item_id}", headers=auth("alice")).status_code == 204
    assert db.all("vaultItems") == {} and db.all("chunks") == {}
    assert fake_storage.deleted == [f"{VAULT_PREFIX}item1/lecture9.pdf"]
    assert "storagePath" not in body["item"]
    assert client.delete(f"/api/vault/items/{item_id}", headers=auth("alice")).status_code == 404


# ----------------------------------------------------------------- run log and undo


def test_run_log_is_per_user_newest_first(client, db, fake_storage, stubs):
    _ingest(client, fake_storage)
    runs = client.get("/api/agents/runs", headers=auth("alice")).json()["runs"]
    assert {r["agent"] for r in runs} == {"Orchestrator", "Organizer", "Lecture Digest"}
    assert runs == sorted(runs, key=lambda r: r["createdAt"], reverse=True)
    assert "undo" not in runs[0]  # undo payload stays server-side
    assert client.get("/api/agents/runs", headers=auth("bob")).json()["runs"] == []
    assert client.get("/api/agents/runs?limit=1", headers=auth("alice")).json()["runs"].__len__() == 1


def test_undo_refile_returns_item_to_unsorted(client, db, fake_storage, stubs):
    body = _ingest(client, fake_storage)
    run_id, item_id = body["undoRunId"], body["item"]["id"]

    assert client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("bob")).status_code == 404
    res = client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("alice"))
    assert res.status_code == 200, res.text
    assert res.json()["filedIn"] == "Unsorted"
    item = db.all("vaultItems")[item_id]
    assert item["courseId"] is None and item["week"] is None
    assert all(c["courseId"] is None for c in db.all("chunks").values())
    run = db.all("agentRuns")[run_id]
    assert run["undone"] is True and run["undoable"] is False
    assert client.post(f"/api/agents/runs/{run_id}/undo", headers=auth("alice")).status_code == 409


def test_undo_restores_folder_hint(client, db, fake_storage, stubs):
    payload = {**upload(fake_storage), "courseId": "CS2001"}  # week chosen by the Organizer
    body = client.post("/api/vault/ingest", json=payload, headers=auth("alice")).json()
    assert body["filedIn"] == "CS2001 Data Structures › Week 5" and body["undoRunId"]
    res = client.post(f"/api/agents/runs/{body['undoRunId']}/undo", headers=auth("alice")).json()
    assert res["filedIn"] == "CS2001 Data Structures"


def test_undo_errors(client, db, fake_storage, stubs):
    body = _ingest(client, fake_storage)
    digest_run = next(k for k, v in db.all("agentRuns").items() if v["agent"] == "Lecture Digest")
    assert client.post(f"/api/agents/runs/{digest_run}/undo", headers=auth("alice")).status_code == 400
    assert client.post("/api/agents/runs/nope/undo", headers=auth("alice")).status_code == 404
    client.delete(f"/api/vault/items/{body['item']['id']}", headers=auth("alice"))
    assert client.post(f"/api/agents/runs/{body['undoRunId']}/undo", headers=auth("alice")).status_code == 409


def test_load_user_courses_unordered_batch_results_not_shifted():
    """Firestore get_all order is not guaranteed; code/title must stay with id."""
    from app.services.vault_store import load_user_courses
    from tests.fakes import FakeFirestore

    db = FakeFirestore()
    courses = {
        "SS-3014": "Professional Ethics",
        "AI-3202": "Machine Learning",
        "AI-3203": "Artificial Neural Networks & Deep Learning",
    }
    for code, title in courses.items():
        db.collection("universities").document("dawood-uet").collection("courses").document(code).set(
            {"code": code, "title": title}
        )
    # Simulate Firestore returning snapshots in document-id order while the
    # profile lists courses in onboarding order (SS first, as in production).
    real_get_all = db.get_all if hasattr(db, "get_all") else None
    def unordered_get_all(refs):
        snaps = [ref.get() for ref in refs]
        return sorted(snaps, key=lambda s: s.id)
    db.get_all = unordered_get_all
    profile = {"uniId": "dawood-uet", "courses": ["SS-3014", "AI-3203", "AI-3202"]}
    loaded = load_user_courses(db, profile)
    assert [(c["id"], c["code"], c["title"]) for c in loaded] == [
        ("AI-3202", "AI-3202", "Machine Learning"),
        ("AI-3203", "AI-3203", "Artificial Neural Networks & Deep Learning"),
        ("SS-3014", "SS-3014", "Professional Ethics"),
    ]
