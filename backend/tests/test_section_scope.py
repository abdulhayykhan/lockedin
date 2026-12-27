"""Section sharing scope: my section only vs all sections of this course."""

from pathlib import Path

from tests.conftest import UNI, auth
from tests.pdf_fixture import make_pdf

ROOT = Path(__file__).resolve().parents[2]
SECTION_A = "BSCS-3A-CS2001"
SECTION_B = "BSCS-3B-CS2001"


def _seed(db, fake_storage):
    sections = db.collection("universities").document(UNI).collection("sections")
    for section_id, code, degree, semester, course, members in (
        (SECTION_A, "A", "BSCS", 3, "CS2001", ["alice", "bob"]),
        (SECTION_B, "B", "BSCS", 3, "CS2001", ["dave"]),
        ("BSCS-4B-CS2001", "B", "BSCS", 4, "CS2001", ["eve"]),
        ("BSSE-3B-CS2001", "B", "BSSE", 3, "CS2001", ["frank"]),
        ("BSCS-3B-CS2005", "B", "BSCS", 3, "CS2005", ["grace"]),
    ):
        sections.document(section_id).set(
            {
                "id": section_id,
                "uniId": UNI,
                "name": f"{degree}-{semester}{code}",
                "sectionCode": code,
                "degree": degree,
                "semester": semester,
                "courseId": course,
                "courseCode": course,
                "members": members,
            }
        )
    profiles = {
        "alice": ("BSCS", 3, "A", [SECTION_A]),
        "bob": ("BSCS", 3, "A", [SECTION_A]),
        "dave": ("BSCS", 3, "B", [SECTION_B]),
        "eve": ("BSCS", 4, "B", ["BSCS-4B-CS2001"]),
        "frank": ("BSSE", 3, "B", ["BSSE-3B-CS2001"]),
        "grace": ("BSCS", 3, "B", ["BSCS-3B-CS2005"]),
    }
    for uid, (degree, semester, code, section_ids) in profiles.items():
        db.collection("users").document(uid).set(
            {
                "uid": uid,
                "email": f"{uid}@nu.edu.pk",
                "uniId": UNI,
                "name": uid.title(),
                "degree": degree,
                "semester": semester,
                "sectionName": code,
                "sectionIds": section_ids,
                "courses": ["CS2001", "CS2005"],
                "role": "student",
                "onboarded": True,
            }
        )
    fake_storage.blobs[f"tenants/{UNI}/users/alice/vault/x/avl.pdf"] = make_pdf("AVL trees.")
    db.collection("vaultItems").document("item-1").set(
        {
            "id": "item-1",
            "uid": "alice",
            "uniId": UNI,
            "kind": "file",
            "courseId": "CS2001",
            "title": "AVL notes",
            "category": "notes",
            "visibility": "private",
            "sectionId": None,
            "fileName": "avl.pdf",
            "mimeType": "application/pdf",
            "storagePath": f"tenants/{UNI}/users/alice/vault/x/avl.pdf",
            "summary": "AVL trees.",
            "createdAt": "2026-12-01T00:00:00+00:00",
        }
    )
    db.collection("chunks").document("item-1-chunk").set(
        {
            "itemId": "item-1",
            "uid": "alice",
            "uniId": UNI,
            "index": 0,
            "text": "AVL trees.",
            "visibility": "private",
            "sectionId": None,
            "courseId": "CS2001",
        }
    )


def _item(db):
    return db.collection("vaultItems").document("item-1").get().to_dict()


def _chunk(db):
    return db.collection("chunks").document("item-1-chunk").get().to_dict()


def _set_scope(client, scope):
    return client.patch(
        "/api/vault/items/item-1/visibility",
        headers=auth("alice"),
        json={"visibility": "section", "sectionId": SECTION_A, "sectionScope": scope},
    )


def _download(client, uid):
    return client.get("/api/vault/items/item-1/download-url", headers=auth(uid)).status_code


def test_my_section_only_then_all_sections_then_back(client, db, stubs, fake_storage):
    _seed(db, fake_storage)

    res = _set_scope(client, "own")
    assert res.status_code == 200, res.text
    assert res.json()["sectionScope"] == "own"
    assert res.json()["item"]["sectionScope"] == "own"
    assert _chunk(db)["sectionScope"] == "own"
    assert _download(client, "bob") == 200
    assert _download(client, "dave") == 404
    section_b = client.get(f"/api/sections/{SECTION_B}", headers=auth("dave")).json()
    assert section_b["sharedItems"] == []

    calls_before = stubs.calls.count("moderation")
    res = _set_scope(client, "all")
    assert res.status_code == 200, res.text
    assert res.json()["moderated"] is True
    assert stubs.calls.count("moderation") == calls_before + 1
    assert _item(db)["sectionScope"] == "all"
    assert _chunk(db)["sectionScope"] == "all"
    assert _download(client, "bob") == 200
    assert _download(client, "dave") == 200
    # Same course alone is not enough: degree, semester, and course must match.
    assert _download(client, "eve") == 404
    assert _download(client, "frank") == 404
    assert _download(client, "grace") == 404
    section_b = client.get(f"/api/sections/{SECTION_B}", headers=auth("dave")).json()
    assert [item["id"] for item in section_b["sharedItems"]] == ["item-1"]
    assert section_b["sharedItems"][0]["sectionScope"] == "all"

    from app.services.user_flow import accessible_vault_items

    dave_profile = db.collection("users").document("dave").get().to_dict()
    assert [i["id"] for i in accessible_vault_items(db, uid="dave", profile=dave_profile)] == [
        "item-1"
    ]

    calls_before = stubs.calls.count("moderation")
    res = _set_scope(client, "own")
    assert res.status_code == 200, res.text
    assert res.json()["moderated"] is False
    assert stubs.calls.count("moderation") == calls_before
    assert _download(client, "dave") == 404
    assert _chunk(db)["sectionScope"] == "own"


def test_upload_can_choose_all_sections(client, db, stubs, fake_storage):
    _seed(db, fake_storage)
    res = client.post(
        "/api/vault/ingest",
        headers=auth("alice"),
        json={
            "kind": "note",
            "title": "AVL revision",
            "text": "AVL rotations keep the tree balanced.",
            "courseId": "CS2001",
            "visibility": "section",
            "sectionScope": "all",
        },
    )
    assert res.status_code == 200, res.text
    item = res.json()["item"]
    assert item["visibility"] == "section"
    assert item["sectionScope"] == "all"
    assert _download(client, "dave") == 404  # the original private item
    assert (
        client.get(
            f"/api/vault/items/{item['id']}/download-url", headers=auth("dave")
        ).status_code
        == 404
    )  # notes have no file to download; access is via Section Space
    section_b = client.get(f"/api/sections/{SECTION_B}", headers=auth("dave")).json()
    assert item["id"] in [shared["id"] for shared in section_b["sharedItems"]]


def test_finals_material_respects_explicit_scope_and_keeps_legacy(client, db):
    def user(uid, section_ids):
        db.collection("users").document(uid).set(
            {
                "uid": uid,
                "email": f"{uid}@students.duet.edu.pk",
                "uniId": "dawood-uet",
                "name": uid.title(),
                "degree": "BSAI",
                "semester": 5,
                "sectionName": "C",
                "sectionIds": section_ids,
                "courses": ["AI-3202"],
                "role": "student",
                "onboarded": True,
            }
        )

    user("owner5", ["BSAI-5A-AI-3202"])
    user("reader5", ["BSAI-5C-AI-3202"])
    sections = db.collection("universities").document("dawood-uet").collection("sections")
    for section_id, code, members in (
        ("BSAI-5A-AI-3202", "A", ["owner5"]),
        ("BSAI-5C-AI-3202", "C", ["reader5"]),
    ):
        sections.document(section_id).set(
            {
                "id": section_id,
                "uniId": "dawood-uet",
                "name": f"BSAI-5{code}",
                "sectionCode": code,
                "degree": "BSAI",
                "semester": 5,
                "courseId": "AI-3202",
                "members": members,
            }
        )
    for item_id, scope in (("own-ml", "own"), ("all-ml", "all"), ("legacy-ml", None)):
        data = {
            "uid": "owner5",
            "uniId": "dawood-uet",
            "courseId": "AI-3202",
            "courseCode": "AI-3202",
            "title": item_id,
            "fileName": f"{item_id}.pdf",
            "kind": "file",
            "visibility": "section",
            "sectionId": "BSAI-5A-AI-3202",
            "storagePath": f"tenants/dawood-uet/vault/{item_id}.pdf",
        }
        if scope is not None:
            data["sectionScope"] = scope
        db.collection("vaultItems").document(item_id).set(data)

    view = client.get("/api/finals-prep", headers=auth("reader5")).json()
    ml = next(c for c in view["courses"] if c["code"] == "AI-3202")
    material_ids = {m["id"] for m in ml["material"]}
    assert material_ids == {"all-ml", "legacy-ml"}
    for item_id, expected in (("own-ml", 404), ("all-ml", 200), ("legacy-ml", 200)):
        res = client.get(
            f"/api/finals-prep/material/{item_id}/download-url", headers=auth("reader5")
        )
        assert res.status_code == expected, (item_id, res.text)


def test_vault_ui_offers_section_scope_choice():
    vault_html = (ROOT / "frontend/vault.html").read_text(encoding="utf-8")
    vault_js = (ROOT / "frontend/js/pages/vault.js").read_text(encoding="utf-8")
    for marker in (
        'name="add-section-scope"',
        'name="item-section-scope"',
        "My section only",
        "All sections of this course",
    ):
        assert marker in vault_html
    assert "sectionScope" in vault_js
    assert "all sections of this course in your degree and semester" in vault_js
