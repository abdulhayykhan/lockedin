"""Pydantic schemas for Phase 6 Social (profiles, connections, feed, Study Buddy Match, study rooms)."""

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


class ProjectItem(BaseModel):
    """Student portfolio project shown on profile."""

    title: str = Field(..., min_length=2, max_length=100)
    description: str = Field(default="", max_length=300)
    agenda: str = Field(default="", max_length=1000)
    link: Optional[str] = Field(default=None, max_length=300)

    @field_validator("link")
    @classmethod
    def _https_link(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        clean = v.strip()
        if not clean.lower().startswith(("https://", "http://")) or " " in clean:
            raise ValueError("Project link must be an http(s) URL.")
        return clean


class PrivacySettings(BaseModel):
    """Granular profile privacy settings."""

    profileVisibility: Literal["public", "university", "private"] = "public"
    allowMessages: Literal["verified", "connections", "none"] = "verified"
    showActivity: bool = True


class ProfileUpdateRequest(BaseModel):
    """Update student profile details, skills, projects, and privacy."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    skills: Optional[list[str]] = Field(default=None, max_length=30)
    interests: Optional[list[str]] = Field(default=None, max_length=30)
    goals: Optional[str] = Field(default=None, max_length=500)
    projects: Optional[list[ProjectItem]] = Field(default=None, max_length=20)
    privacy: Optional[PrivacySettings] = None
    # Opt-in only; absent/False means no deadline reminder emails are sent.
    emailDeadlineReminders: Optional[bool] = None
    # Opt-in only; absent/False means conflict alerts stay in-app for the CR.
    emailConflictAlerts: Optional[bool] = None


class ConnectionRequestPayload(BaseModel):
    """Send a connection request to another verified student."""

    targetUid: str = Field(..., min_length=1, max_length=128)


class BuddySuggestion(BaseModel):
    """One peer recommended by Study Buddy Match."""

    uid: str
    reason: str = Field(..., min_length=2, max_length=240)
    sharedFocus: list[str] = Field(default_factory=list, max_length=10)
    score: int = Field(default=80, ge=1, le=100)


class StudyBuddyMatchResult(BaseModel):
    """Structured output of the Study Buddy Match agent."""

    suggestions: list[BuddySuggestion] = Field(default_factory=list)


class CreatePostRequest(BaseModel):
    """Create a feed post."""

    kind: Literal["resource", "question", "achievement", "event"] = "resource"
    title: str = Field(..., min_length=2, max_length=140)
    content: str = Field(..., min_length=2, max_length=4000)
    visibility: Literal["public", "university"] = "university"
    tags: list[str] = Field(default_factory=list, max_length=10)


class CommentRequest(BaseModel):
    """Add a comment on a feed post."""

    text: str = Field(..., min_length=1, max_length=1000)


class CreateRoomRequest(BaseModel):
    """Create a cross-university topic study room."""

    name: str = Field(..., min_length=2, max_length=100)
    topic: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="", max_length=300)
    agenda: str = Field(default="", max_length=1000)


class RoomMessageRequest(BaseModel):
    """Post a chat message into a study room."""

    text: str = Field(..., min_length=1, max_length=2000)
