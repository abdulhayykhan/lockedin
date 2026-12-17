"""Schemas for safety, CR claims, rollover, admin, account, and messaging."""

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ReportTargetType = Literal[
    "post",
    "comment",
    "room",
    "room_message",
    "profile",
    "vault_item",
    "section_note",
    "direct_message",
    "deadline",
    "group",
]
ReportCategory = Literal[
    "harassment",
    "hate",
    "spam",
    "scam",
    "sexual",
    "violence",
    "personal_data",
    "academic_integrity",
    "other",
]


class ReportRequest(BaseModel):
    targetType: ReportTargetType
    targetId: str = Field(..., min_length=1, max_length=160)
    parentId: Optional[str] = Field(default=None, max_length=160)
    category: ReportCategory = "other"
    details: str = Field(default="", max_length=1000)


class BlockRequest(BaseModel):
    targetUid: str = Field(..., min_length=1, max_length=128)


class ResolveReportRequest(BaseModel):
    action: Literal["dismiss", "remove_content", "warn", "restrict_sharing", "unrestrict_sharing"]
    note: str = Field(default="", max_length=1000)


class CrClaimRequest(BaseModel):
    cohortId: str = Field(..., min_length=2, max_length=80)


class CrTransferRequest(BaseModel):
    cohortId: str = Field(..., min_length=2, max_length=80)
    targetUid: str = Field(..., min_length=1, max_length=128)


class AdminCrRequest(BaseModel):
    uniId: str = Field(..., min_length=1, max_length=80)
    cohortId: str = Field(..., min_length=2, max_length=80)
    crUid: Optional[str] = Field(default=None, max_length=128)
    reason: str = Field(default="", max_length=500)


class CustomCourseInput(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    title: str = Field(..., min_length=2, max_length=120)
    department: str = Field(default="Computer Science", max_length=100)
    creditHours: int = Field(default=3, ge=1, le=6)


class RolloverRequest(BaseModel):
    semester: int = Field(..., ge=1, le=12)
    sectionName: str = Field(..., min_length=1, max_length=20)
    courseIds: list[str] = Field(default_factory=list, max_length=40)
    customCourses: list[CustomCourseInput] = Field(default_factory=list, max_length=40)
    confirm: bool = False
    conflictHandovers: list[dict[str, Any]] = Field(default_factory=list, max_length=50)


class SnoozeRequest(BaseModel):
    days: int = Field(default=14, ge=1, le=60)


class SemesterReportRequest(BaseModel):
    semester: Optional[int] = Field(default=None, ge=1, le=12)
    publishHighlights: bool = False
    visibility: Literal["public", "university", "private"] = "private"


class SemesterReportUpdate(BaseModel):
    publishHighlights: Optional[bool] = None
    visibility: Optional[Literal["public", "university", "private"]] = None
    dismissSuggestionId: Optional[str] = Field(default=None, max_length=200)


class PasswordChangeRequest(BaseModel):
    newPassword: str = Field(..., min_length=8, max_length=128)


class DirectMessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class NotificationPreferencesRequest(BaseModel):
    categories: dict[str, dict[str, bool]] = Field(default_factory=dict)
    quietHours: Optional[dict[str, Any]] = None


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(..., max_length=1000)
    keys: dict[str, str] = Field(default_factory=dict)


class CourseUpsertRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    title: str = Field(..., min_length=2, max_length=120)
    department: str = Field(default="Computer Science", max_length=100)
    creditHours: int = Field(default=3, ge=1, le=6)
    semester: Optional[int] = Field(default=None, ge=1, le=12)
    degrees: list[str] = Field(default_factory=list, max_length=20)
    active: bool = True


class SectionUpsertRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=40)
    courseId: str = Field(..., min_length=1, max_length=60)
    degree: str = Field(default="", max_length=40)
    semester: Optional[int] = Field(default=None, ge=1, le=12)
    sectionCode: str = Field(default="", max_length=20)
    archived: bool = False


class SectionCatalogUpsertRequest(BaseModel):
    degree: str = Field(..., min_length=2, max_length=40)
    semester: int = Field(..., ge=1, le=12)
    sectionCode: str = Field(..., min_length=1, max_length=20)
    active: bool = True


class LaunchChecklistRequest(BaseModel):
    pilotStatus: Optional[Literal["live", "opening_soon", "paused"]] = None
    checklist: dict[str, bool] = Field(default_factory=dict)
    supportContact: Optional[str] = Field(default=None, max_length=200)
    moderationOwner: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=1000)


class RoomAgendaRequest(BaseModel):
    agenda: str = Field(default="", max_length=1000)
    summary: Optional[str] = Field(default=None, max_length=2000)


class AdminUserUpdateRequest(BaseModel):
    role: Optional[Literal["student", "university_admin", "platform_admin"]] = None
    sharingRestricted: Optional[bool] = None
    reason: str = Field(default="", max_length=500)
