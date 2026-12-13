"""Pydantic schemas for Phase 3 Smart Tracker (deadlines, plans, notifications)."""

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

DeadlineType = Literal["quiz", "assignment", "presentation", "lab", "midterm", "final", "other"]
DeadlineStatus = Literal["confirmed", "unconfirmed", "conflict"]
PriorityLevel = Literal["low", "medium", "high"]


def _iso_due(value: str) -> str:
    """Accept only ISO-8601 dates (YYYY-MM-DD) or datetimes, so calendars and reminders can sort them."""
    value = value.strip()
    try:
        if len(value) == 10:
            date.fromisoformat(value)
        else:
            datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Use an ISO date like 2026-12-15 or 2026-12-15T10:00:00.") from exc
    return value


class ExtractedDeadline(BaseModel):
    """Single deadline parsed by the Deadline Tracker agent."""

    title: str = Field(..., min_length=2, max_length=140)
    type: DeadlineType = "assignment"
    courseCode: Optional[str] = Field(default=None, max_length=30)
    courseId: Optional[str] = Field(default=None, max_length=40)
    dueAt: str = Field(..., min_length=4, max_length=64)
    topics: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=300)


class DeadlineExtractResult(BaseModel):
    """Structured output of the Deadline Tracker agent."""

    deadlines: list[ExtractedDeadline] = Field(default_factory=list)


class DeadlineExtractRequest(BaseModel):
    """Input to POST /api/tracker/extract (text, uploaded screenshot/file, or both)."""

    text: Optional[str] = Field(default=None, max_length=20000)
    storagePath: Optional[str] = Field(default=None, max_length=500)
    contentHash: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    mimeType: Optional[str] = Field(default=None, max_length=120)
    sectionId: Optional[str] = Field(default=None, max_length=80)


class DeadlinePublishItem(BaseModel):
    """One deadline submitted by a CR or student for a section."""

    title: str = Field(..., min_length=2, max_length=140)
    type: DeadlineType = "assignment"
    courseId: str = Field(..., min_length=1, max_length=40)
    dueAt: str = Field(..., min_length=4, max_length=64)
    topics: list[str] = Field(default_factory=list, max_length=20)
    notes: str = Field(default="", max_length=300)
    source: Literal["cr", "student", "outline", "agent"] = "cr"
    # The announcement snippet the date came from, shown to the section so
    # classmates can check the proposal against its source.
    sourceText: str = Field(default="", max_length=2000)

    @field_validator("dueAt")
    @classmethod
    def _check_due(cls, value: str) -> str:
        return _iso_due(value)


class PublishDeadlinesRequest(BaseModel):
    """Payload for CR publish or student proposal."""

    deadlines: list[DeadlinePublishItem] = Field(..., min_length=1, max_length=30)


class ResolveConflictRequest(BaseModel):
    """CR resolution for a conflicting deadline."""

    chosenDueAt: str = Field(..., min_length=4, max_length=64)
    chosenTitle: Optional[str] = Field(default=None, max_length=140)
    # The competing deadline the CR picked, when resolving from the queue.
    chosenDeadlineId: Optional[str] = Field(default=None, max_length=80)

    @field_validator("chosenDueAt")
    @classmethod
    def _check_due(cls, value: str) -> str:
        return _iso_due(value)


class StudyTask(BaseModel):
    """Single task inside a student's weekly study plan."""

    id: str = Field(..., min_length=1, max_length=60)
    date: str = Field(..., min_length=8, max_length=32)
    title: str = Field(..., min_length=2, max_length=160)
    courseId: Optional[str] = Field(default=None, max_length=40)
    deadlineId: Optional[str] = Field(default=None, max_length=60)
    durationMins: int = Field(default=45, ge=15, le=240)
    priority: PriorityLevel = "medium"
    done: bool = False


class PlannerResult(BaseModel):
    """Structured output of the Planner agent."""

    summary: str = Field(default="Weekly study plan", max_length=300)
    tasks: list[StudyTask] = Field(default_factory=list)


class ReminderItem(BaseModel):
    """Single reminder drafted by the Reminder agent."""

    title: str = Field(..., min_length=2, max_length=120)
    body: str = Field(..., min_length=2, max_length=280)
    deadlineId: Optional[str] = Field(default=None, max_length=60)
    urgency: PriorityLevel = "medium"


class ReminderResult(BaseModel):
    """Structured output of the Reminder agent."""

    reminders: list[ReminderItem] = Field(default_factory=list)


class TaskToggleRequest(BaseModel):
    """Toggle completion status of a daily task in the student's study plan."""

    done: bool


class AttendanceInput(BaseModel):
    """Manual attendance numbers typed by the student. Never university data."""

    courseId: str = Field(..., min_length=1, max_length=40)
    attended: int = Field(..., ge=0, le=1000)
    total: int = Field(..., ge=0, le=1000)
    targetPct: float = Field(default=75, ge=1, le=100)


class GpaInput(BaseModel):
    current: float = Field(..., ge=0, le=4)
    target: float = Field(..., ge=0, le=4)
    creditsDone: float = Field(default=0, ge=0, le=1000)
    creditsNext: float = Field(default=0, ge=0, le=200)


class AcademicGuidanceRequest(BaseModel):
    attendance: list[AttendanceInput] = Field(default_factory=list, max_length=20)
    gpa: Optional[GpaInput] = None
