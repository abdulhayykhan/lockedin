"""Local browser test harness for lockedin (no Firebase project or Gemini key needed).

Serves the real frontend and the real FastAPI routes on http://localhost:8000, with:
- an import map that swaps the Firebase CDN modules for small stubs (tests/e2e/stubs),
- an in-memory Firestore and Storage (tests/fakes.py) seeded with demo students,
- deterministic stand-ins for the Gemini-backed agents.

Run from the backend folder:
    .venv/Scripts/python -m tests.e2e.server
Then open http://localhost:8000/vault.html. Set localStorage "e2e_uid" to switch user
(alice, bob or carol). Never deploy this: it trusts the uid in the bearer token.
"""

import os
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
STUBS_DIR = Path(__file__).resolve().parent / "stubs"
sys.path.insert(0, str(BACKEND_DIR))
os.environ["GOOGLE_API_KEY"] = ""

import uvicorn  # noqa: E402
from fastapi import Header, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.agents import lecture_digest, moderation, organizer, outline_parser  # noqa: E402
from app.agents.moderation import ModerationResult  # noqa: E402
from app.auth import CurrentUser, get_current_user, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.vault import LectureDigestResult, OrganizerResult, OutlineParserResult  # noqa: E402
from app.services import embeddings, storage  # noqa: E402
from app.services.gemini import GeminiUnavailableError  # noqa: E402
from tests.conftest import seed_basic  # noqa: E402
from tests.fakes import FakeFirestore, FakeStorage  # noqa: E402

CDN = "https://www.gstatic.com/firebasejs/11.0.2/"
IMPORT_MAP = (
    '<script type="importmap">{"imports": {'
    + ", ".join(
        f'"{CDN}firebase-{name}.js": "/__stubs__/firebase-{name}.js"'
        for name in ("app", "auth", "firestore", "storage")
    )
    + "}}</script>"
)

db = FakeFirestore()
seed_basic(db)
for uid, name in (("alice", "Alice Khan"), ("bob", "Bilal Ahmed"), ("carol", "Carol D'Souza")):
    db.collection("users").document(uid).update(
        {"name": name, "uniName": "FAST NUCES (Karachi)", "degree": "BSCS", "sectionName": "A", "sectionIds": []}
    )
# One Data Structures section led by alice (CR); bob is a CR-role student of another section.
db.collection("universities").document("fast-nuces").collection("sections").document("BSCS-3A-CS2001").set(
    {
        "id": "BSCS-3A-CS2001", "uniId": "fast-nuces", "courseId": "CS2001", "courseCode": "CS2001",
        "courseTitle": "Data Structures", "crUid": "alice", "members": ["alice", "bob"],
    }
)
db.collection("users").document("alice").update({"role": "cr", "sectionIds": ["BSCS-3A-CS2001"]})
db.collection("users").document("bob").update({"role": "cr", "sectionIds": ["BSCS-3A-CS2001"]})
db.collection("vaultItems").document("e2e-shared").set(
    {
        "uid": "bob", "uniId": "fast-nuces", "courseId": "CS2001", "title": "Heaps cheat sheet",
        "summary": "Binary heap operations", "visibility": "university", "createdAt": "2026-12-01T00:00:00",
    }
)
db.collection("users").document("newbie").set(
    {"uid": "newbie", "email": "newbie@nu.edu.pk", "uniId": "fast-nuces", "onboarded": False}
)
blob_store = FakeStorage()
blob_types: dict[str, str] = {}


# ------------------------------------------------------------- deterministic agents


async def fake_organizer(parts, courses, hint_course_id, hint_week, item_meta, user_id):
    name = (item_meta.get("fileName") or item_meta.get("title") or item_meta.get("url") or "").lower()
    if "fail" in name:
        raise GeminiUnavailableError("simulated outage")
    course = "CS2005" if re.search(r"\b(db|database|sql)", name) else "CS2001"
    week = re.search(r"week[\s_-]*(\d+)", name)
    category = "outline" if "outline" in name else "notes" if item_meta.get("kind") == "note" else "lecture"
    stem = re.sub(r"\.[a-z0-9]+$", "", item_meta.get("fileName") or item_meta.get("title") or "Untitled")
    return OrganizerResult(
        courseId=course if course in {c["id"] for c in courses} else None,
        week=int(week.group(1)) if week else None,
        title=stem.replace("_", " ").replace("-", " ").title()[:80] or "Untitled",
        tags=["e2e", category],
        category=category,
        confidence=0.8,
        reason="Deterministic e2e organizer",
    )


async def fake_digest(parts, title, user_id):
    return LectureDigestResult(
        summary=f"Summary of {title}: the key ideas in plain language.",
        keyPoints=["First key point", "Second key point"],
        flashcards=[{"question": f"What is {title} about?", "answer": "The main topic of the lecture."}],
    )


async def fake_outline(parts, title, user_id):
    return OutlineParserResult.model_validate(
        {
            "courseTitle": "Data Structures",
            "instructor": {"name": "Dr. Sana", "email": "sana@nu.edu.pk"},
            "weeklyTopics": [{"week": 1, "topic": "Arrays"}, {"week": 2, "topic": "Linked lists"}],
            "gradingWeights": [{"component": "Final", "weightPct": 40}, {"component": "Midterm", "weightPct": 25}],
            "assessments": [{"title": "Midterm", "type": "midterm", "date": "2026-10-20", "weightPct": 25}],
        }
    )


async def fake_moderation(text, *, context, user_id):
    return ModerationResult(decision="allow", reason="E2E harness allows everything.")


async def fake_embed(texts, task_type="RETRIEVAL_DOCUMENT"):
    return [[0.0, 0.1, 0.2] for _ in texts]


organizer.run = fake_organizer
lecture_digest.run = fake_digest
outline_parser.run = fake_outline
embeddings.embed_texts = fake_embed
moderation.run = fake_moderation
storage.read_bytes = blob_store.read_bytes
storage.delete_blob = blob_store.delete_blob


def fake_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    uid = authorization.removeprefix("Bearer ").strip()
    data = db.collection("users").document(uid).get().to_dict() or {}
    return CurrentUser(uid=uid, email=data.get("email"), role=data.get("role", "student"), uni_id=data.get("uniId"))


app.dependency_overrides[get_db] = lambda: db
app.dependency_overrides[get_current_user] = fake_user


# ------------------------------------------------------------- fake Firebase endpoints


@app.get("/__e2e__/doc")
async def e2e_doc(path: str):
    parts = tuple(path.split("/"))
    data = db.docs.get(parts)
    return JSONResponse({"exists": data is not None, "data": data})


@app.put("/__e2e__/blob")
async def e2e_put_blob(path: str, request: Request):
    blob_store.blobs[path] = await request.body()
    blob_types[path] = request.headers.get("content-type", "application/octet-stream")
    return {"ok": True}


@app.get("/__e2e__/blob")
async def e2e_get_blob(path: str):
    if path not in blob_store.blobs:
        raise HTTPException(status_code=404)
    return Response(blob_store.blobs[path], media_type=blob_types.get(path))


@app.delete("/__e2e__/blob")
async def e2e_delete_blob(path: str):
    blob_store.delete_blob(path)
    return {"ok": True}


@app.get("/__e2e__/state")
async def e2e_state():
    """Counts for assertions from the browser test."""
    return {
        "vaultItems": len(db.all("vaultItems")),
        "chunks": len(db.all("chunks")),
        "agentRuns": len(db.all("agentRuns")),
        "blobs": sorted(blob_store.blobs),
    }


@app.get("/__stubs__/{name}")
async def e2e_stub(name: str):
    path = STUBS_DIR / name
    if not re.fullmatch(r"firebase-[a-z]+\.js", name) or not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="text/javascript")


@app.get("/")
async def e2e_index():
    return await e2e_page("index")


@app.get("/{page}.html")
async def e2e_page(page: str):
    path = FRONTEND_DIR / f"{page}.html"
    if not re.fullmatch(r"[a-z-]+", page) or not path.exists():
        raise HTTPException(status_code=404)
    html = path.read_text(encoding="utf-8").replace("<head>", f"<head>\n  {IMPORT_MAP}", 1)
    return HTMLResponse(html)


app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="frontend")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_PORT", "8000")), log_level="warning")
