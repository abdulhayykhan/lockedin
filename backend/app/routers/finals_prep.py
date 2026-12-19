"""Finals Prep endpoints: curated pack, per-student progress, assessment.

Eligibility (DUET, BSAI, semester 5) is enforced on every endpoint here.
The pack itself is prepared once and shared; no agent runs per account.
"""

from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import CurrentUser, get_current_user, get_db
from app.rate_limit import write_rate_limit
from app.services import finals_prep, safety, storage
from app.services.vault_store import load_profile

router = APIRouter(prefix="/api", tags=["finals-prep"])


class TopicToggleRequest(BaseModel):
    done: bool


class QuizSubmitRequest(BaseModel):
    answers: list[Optional[int]] = Field(default_factory=list, max_length=100)


class AppendTopicRequest(BaseModel):
    courseCode: str = Field(..., min_length=3, max_length=20)
    title: str = Field(..., min_length=3, max_length=300)
    detail: str = Field(default="", max_length=1000)


def _can_open_section_material(
    db: Any, profile: dict[str, Any], uid: str, data: dict[str, Any]
) -> bool:
    from app.agents.section_sync import reconciled_section_ids
    from app.services.sharing import can_access_finals_material

    return can_access_finals_material(
        data, member_section_ids=reconciled_section_ids(db, profile, uid)
    )


def _profile(db: Any, user: CurrentUser) -> dict[str, Any]:
    snap = db.collection("users").document(user.uid).get()
    return (snap.to_dict() or {}) if snap.exists else {}


@router.get("/finals-prep")
async def get_finals_prep(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = _profile(db, user)
    finals_prep.require_eligible(profile)
    return finals_prep.pack_view(db, uid=user.uid, profile=profile)


@router.get("/finals-prep/summary")
async def get_finals_prep_summary(
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    return finals_prep.summary(db, uid=user.uid, profile=_profile(db, user))


@router.post(
    "/finals-prep/topics/{topic_id}/toggle",
    dependencies=[Depends(write_rate_limit("finals-prep-toggle", 300, 3600))],
)
async def toggle_topic(
    topic_id: str,
    payload: TopicToggleRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = _profile(db, user)
    finals_prep.require_eligible(profile)
    pack = finals_prep.load_pack(db)
    known = {
        topic["id"]
        for course in pack.get("courses", [])
        for topic in course.get("topics", [])
    }
    if topic_id not in known:
        raise HTTPException(status_code=404, detail="Topic not found in the Finals Prep pack.")
    progress = finals_prep.set_topic_done(db, user.uid, topic_id, payload.done)
    return {
        "topicId": topic_id,
        "done": payload.done,
        "doneTopics": len(progress["doneTopicIds"]),
        "totalTopics": len(known),
    }


@router.post(
    "/finals-prep/quiz/{course_code}",
    dependencies=[Depends(write_rate_limit("finals-prep-quiz", 60, 3600))],
)
async def submit_quiz(
    course_code: str,
    payload: QuizSubmitRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    profile = _profile(db, user)
    finals_prep.require_eligible(profile)
    return finals_prep.score_quiz(
        db, uid=user.uid, profile=profile, course_code=course_code, answers=payload.answers
    )


@router.get("/finals-prep/material/{item_id}/download-url")
async def material_download_url(
    item_id: str,
    download: bool = False,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Signed URL for shared pack material.

    All-sections and legacy pack material can be opened by eligible
    students across sections. An explicit own-section choice is
    respected. Private items and items outside the pack courses stay
    closed.
    """
    profile = _profile(db, user)
    finals_prep.require_eligible(profile)
    snap = db.collection("vaultItems").document(item_id).get()
    data = (snap.to_dict() or {}) if snap.exists else None
    pack = finals_prep.load_pack(db)
    codes = {c["code"] for c in pack.get("courses", [])}
    code = str((data or {}).get("courseCode") or "")
    if code not in codes:
        course_id = str((data or {}).get("courseId") or "")
        code = next((c for c in codes if course_id.endswith(c)), "")
    if (
        not data
        or not data.get("storagePath")
        or data.get("uniId") != finals_prep.PACK_UNI_ID
        or not code
        or (
            data.get("uid") != user.uid
            and data.get("visibility", "private") not in ("section", "university", "public")
        )
        or (
            data.get("uid") != user.uid
            and data.get("visibility") == "section"
            and not _can_open_section_material(db, profile, user.uid, data)
        )
    ):
        raise HTTPException(status_code=404, detail="Material not found.")
    if data.get("uid") != user.uid:
        safety.assert_not_blocked(db, user.uid, data.get("uid"))
    try:
        url = storage.create_signed_download_url(data["storagePath"])
    except storage.StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    file_name = data.get("fileName") or "file"
    if download:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}download={quote(str(file_name))}"
    return {"url": url, "fileName": file_name}


@router.post(
    "/admin/finals-prep/topics",
    dependencies=[Depends(write_rate_limit("finals-prep-append", 60, 3600))],
)
async def append_topic(
    payload: AppendTopicRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin appends a new topic to the live pack. No code change needed."""
    safety.require_admin(db, user, finals_prep.PACK_UNI_ID)
    topic = finals_prep.append_topic(
        db,
        course_code=payload.courseCode.strip().upper(),
        title=payload.title.strip(),
        detail=payload.detail.strip(),
    )
    return {"topic": topic}
