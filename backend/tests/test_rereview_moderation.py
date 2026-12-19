"""Re-review F1 residual: media moderation on vault sharing.

Media checks used to run only when text extraction came up empty, so
an image-only PPTX/DOCX shared on its title and summary, and a PDF
with a text layer shared without its embedded images ever being
checked. Sharing now inspects the stored file itself on every
widening: uncheckable files stay private, and embedded media reaches
Moderation alongside the text.
"""

import base64
import io
import zipfile

import pytest
from fastapi import HTTPException

from app.services import text_extract, vault_store
from app.services.vault_store import moderation_media_batches, moderation_media_parts
from tests.conftest import UNI, auth

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="
)


def _image_only_pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(io.BytesIO(PNG), Inches(1), Inches(1))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _image_only_docx() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_picture(io.BytesIO(PNG))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _pptx_with_text_and_image() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "Binary Search Trees"
    slide.shapes.add_picture(io.BytesIO(PNG), Inches(1), Inches(2))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _mixed_pdf(text: str = "Week 5 Hashing") -> bytes:
    """One page with a real text layer and an embedded image XObject."""
    stream = (
        f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET "
        "q 100 0 0 100 72 500 cm /Im1 Do Q"
    ).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /Im1 6 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\nstream\n"
        b"\xff\x00\x00\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _file_item(mime: str) -> dict:
    return {"kind": "file", "mimeType": mime, "title": "Lecture slides"}


# ---------------------------------------------------------------- unit


@pytest.mark.parametrize(
    "make,mime",
    [
        (_image_only_pptx, text_extract.PPTX_MIME),
        (_image_only_docx, text_extract.DOCX_MIME),
    ],
)
def test_image_only_office_file_cannot_be_shared(make, mime):
    raw = make()
    assert text_extract.extract_text(raw, mime).strip() == ""
    with pytest.raises(HTTPException) as err:
        moderation_media_parts(_file_item(mime), raw=raw)
    assert err.value.status_code == 400
    assert "stays private" in err.value.detail


def test_empty_text_file_cannot_be_shared():
    with pytest.raises(HTTPException) as err:
        moderation_media_parts(_file_item("text/plain"), raw=b"  \n")
    assert err.value.status_code == 400
    assert "stays private" in err.value.detail


def test_text_file_with_text_needs_no_media_parts():
    assert moderation_media_parts(_file_item("text/plain"), raw=b"AVL rotations.") is None


def test_note_needs_no_media_parts():
    assert moderation_media_parts({"kind": "note", "text": "AVL rotations."}) is None


def test_mixed_pdf_sent_whole_to_moderation():
    raw = _mixed_pdf()
    assert "Week 5 Hashing" in text_extract.extract_text(raw, "application/pdf")
    parts = moderation_media_parts(_file_item("application/pdf"), raw=raw)
    assert len(parts) == 1
    assert parts[0].inline_data.mime_type == "application/pdf"
    assert parts[0].inline_data.data == raw


def test_large_pdf_split_into_page_batches_covering_all_pages(monkeypatch):
    # Shrink the inline cap so a small multi-page fixture takes the
    # large-file path: page-range sub-PDFs, each fitting one check,
    # together covering every page.
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    raw = buf.getvalue()
    monkeypatch.setattr(vault_store, "MAX_MODERATION_MEDIA_BYTES", 1_500)
    batches = moderation_media_batches(_file_item("application/pdf"), raw=raw)
    assert len(batches) > 1
    pages = 0
    for batch in batches:
        assert len(batch) == 1
        part = batch[0]
        assert part.inline_data.mime_type == "application/pdf"
        assert len(part.inline_data.data) <= 1_500
        pages += len(PdfReader(io.BytesIO(part.inline_data.data)).pages)
    assert pages == 12


def test_large_pdf_no_longer_blocked_by_embedded_media_caps(monkeypatch):
    # The old behaviour blocked sharing past 32 embedded images or
    # 10 MB of media. Batching removes that ceiling: the padded
    # fixture still produces checkable batches.
    monkeypatch.setattr(vault_store, "MAX_MODERATION_MEDIA_BYTES", 10_000)
    raw = _mixed_pdf() + b"%" + b"x" * 20_000
    batches = moderation_media_batches(_file_item("application/pdf"), raw=raw)
    assert batches
    for batch in batches:
        for part in batch:
            assert len(part.inline_data.data) <= 10_000


def test_moderation_batches_block_when_no_batch_can_run(monkeypatch):
    monkeypatch.setattr(vault_store, "MAX_MODERATION_MEDIA_PARTS", 0)
    raw = _mixed_pdf() + b"%" + b"x" * 20_000
    with pytest.raises(HTTPException) as err:
        moderation_media_batches(_file_item("application/pdf"), raw=raw)
    assert err.value.status_code == 400
    assert "stays private" in err.value.detail


def test_office_text_plus_embedded_image_sends_image_to_moderation():
    raw = _pptx_with_text_and_image()
    assert "Binary Search Trees" in text_extract.extract_text(raw, text_extract.PPTX_MIME)
    parts = moderation_media_parts(_file_item(text_extract.PPTX_MIME), raw=raw)
    assert len(parts) == 1
    assert parts[0].inline_data.mime_type == "image/png"
    assert parts[0].inline_data.data == PNG


def test_office_uninspectable_embedded_media_blocks_sharing():
    raw = _pptx_with_text_and_image()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(buf, "w") as dst:
        for info in src.infolist():
            dst.writestr(info.filename, src.read(info.filename))
        dst.writestr("ppt/media/vector1.emf", b"\x01\x00\x00\x00")
    with pytest.raises(HTTPException) as err:
        moderation_media_parts(_file_item(text_extract.PPTX_MIME), raw=buf.getvalue())
    assert err.value.status_code == 400
    assert "stays private" in err.value.detail


# ------------------------------------------------------------------ API


def _ingest_file(client, fake_storage, name, mime, raw, visibility="public"):
    path = f"tenants/{UNI}/users/alice/vault/9/{name}"
    fake_storage.blobs[path] = raw
    return client.post(
        "/api/vault/ingest",
        headers=auth("alice"),
        json={
            "kind": "file",
            "storagePath": path,
            "fileName": name,
            "mimeType": mime,
            "sizeBytes": len(raw),
            "visibility": visibility,
        },
    )


def test_image_only_pptx_upload_share_stays_private(client, db, stubs, fake_storage):
    res = _ingest_file(client, fake_storage, "slides.pptx", text_extract.PPTX_MIME, _image_only_pptx())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["item"]["visibility"] == "private"
    assert body["sharingStatus"] == "held_private"
    assert "stays private" in body["sharingMessage"]
    assert "moderation" not in stubs.calls


def test_image_only_docx_upload_share_stays_private(client, db, stubs, fake_storage):
    res = _ingest_file(client, fake_storage, "notes.docx", text_extract.DOCX_MIME, _image_only_docx())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["item"]["visibility"] == "private"
    assert body["sharingStatus"] == "held_private"
    assert "stays private" in body["sharingMessage"]
    assert "moderation" not in stubs.calls


def test_image_only_docx_visibility_widening_blocked_despite_summary_chunks(
    client, db, stubs, fake_storage
):
    raw = _image_only_docx()
    path = f"tenants/{UNI}/users/alice/vault/9/notes.docx"
    fake_storage.blobs[path] = raw
    db.collection("vaultItems").document("item-1").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "kind": "file",
            "title": "Lecture notes",
            "summary": "A harmless looking summary.",
            "mimeType": text_extract.DOCX_MIME,
            "storagePath": path,
            "sizeBytes": len(raw),
            "visibility": "private",
            "sectionId": None,
            "status": "ready",
        }
    )
    # Summary-derived chunks used to count as extracted text and skip
    # the media check entirely.
    db.collection("chunks").document("item-1-chunk").set(
        {
            "itemId": "item-1",
            "uid": "alice",
            "uniId": UNI,
            "index": 0,
            "text": "A harmless looking summary.",
            "visibility": "private",
            "sectionId": None,
        }
    )
    res = client.patch(
        "/api/vault/items/item-1/visibility",
        headers=auth("alice"),
        json={"visibility": "public"},
    )
    assert res.status_code == 400, res.text
    assert "stays private" in res.json()["detail"]
    item = db.collection("vaultItems").document("item-1").get().to_dict()
    assert item["visibility"] == "private"
    assert "moderation" not in stubs.calls


def test_mixed_pdf_upload_share_moderates_whole_file(client, db, stubs, fake_storage):
    raw = _mixed_pdf()
    res = _ingest_file(client, fake_storage, "week5.pdf", "application/pdf", raw)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["sharingStatus"] == "shared"
    assert body["item"]["visibility"] == "public"
    media = getattr(stubs, "moderation_media", None)
    assert media, "moderation must receive the PDF, embedded images included"
    assert media[0].inline_data.mime_type == "application/pdf"
    assert media[0].inline_data.data == raw


def test_mixed_pdf_visibility_widening_moderates_whole_file(client, db, stubs, fake_storage):
    raw = _mixed_pdf()
    path = f"tenants/{UNI}/users/alice/vault/9/week5.pdf"
    fake_storage.blobs[path] = raw
    db.collection("vaultItems").document("item-1").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "kind": "file",
            "title": "Week 5 Hashing",
            "mimeType": "application/pdf",
            "storagePath": path,
            "sizeBytes": len(raw),
            "visibility": "private",
            "sectionId": None,
            "status": "ready",
        }
    )
    db.collection("chunks").document("item-1-chunk").set(
        {
            "itemId": "item-1",
            "uid": "alice",
            "uniId": UNI,
            "index": 0,
            "text": "Week 5 Hashing",
            "visibility": "private",
            "sectionId": None,
        }
    )
    res = client.patch(
        "/api/vault/items/item-1/visibility",
        headers=auth("alice"),
        json={"visibility": "public"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["item"]["visibility"] == "public"
    media = getattr(stubs, "moderation_media", None)
    assert media, "a text layer must not hide embedded images from moderation"
    assert media[0].inline_data.mime_type == "application/pdf"
    assert media[0].inline_data.data == raw


def test_pdf_share_fails_closed_when_file_cannot_be_read(client, db, stubs, fake_storage):
    db.collection("vaultItems").document("item-1").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "kind": "file",
            "title": "Week 5 Hashing",
            "mimeType": "application/pdf",
            "storagePath": f"tenants/{UNI}/users/alice/vault/9/missing.pdf",
            "visibility": "private",
            "sectionId": None,
            "status": "ready",
        }
    )
    db.collection("chunks").document("item-1-chunk").set(
        {
            "itemId": "item-1",
            "uid": "alice",
            "uniId": UNI,
            "index": 0,
            "text": "Week 5 Hashing",
            "visibility": "private",
            "sectionId": None,
        }
    )
    res = client.patch(
        "/api/vault/items/item-1/visibility",
        headers=auth("alice"),
        json={"visibility": "public"},
    )
    assert res.status_code == 503, res.text
    item = db.collection("vaultItems").document("item-1").get().to_dict()
    assert item["visibility"] == "private"


def test_large_pdf_visibility_widening_moderates_every_batch(
    client, db, stubs, fake_storage, monkeypatch
):
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(12):
        writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    raw = buf.getvalue()
    monkeypatch.setattr(vault_store, "MAX_MODERATION_MEDIA_BYTES", 1_500)
    path = f"tenants/{UNI}/users/alice/vault/9/notes.pdf"
    fake_storage.blobs[path] = raw
    db.collection("vaultItems").document("item-1").set(
        {
            "uid": "alice",
            "uniId": UNI,
            "kind": "file",
            "title": "Machine Learning Notes",
            "mimeType": "application/pdf",
            "storagePath": path,
            "sizeBytes": len(raw),
            "visibility": "private",
            "sectionId": None,
            "status": "ready",
        }
    )
    res = client.patch(
        "/api/vault/items/item-1/visibility",
        headers=auth("alice"),
        json={"visibility": "public"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["item"]["visibility"] == "public"
    # One Moderation call per page batch, not one blocked share.
    assert stubs.calls.count("moderation") > 1
