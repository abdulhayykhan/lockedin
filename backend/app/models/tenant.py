"""Schemas for multi-tenant universities, catalog, and student onboarding."""

from typing import Optional
from pydantic import BaseModel, Field, field_validator


class EmailValidateRequest(BaseModel):
    """Request to verify whether an email belongs to a listed university."""

    email: str = Field(..., min_length=5, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
            raise ValueError("Invalid email address")
        return cleaned


class EmailValidateResponse(BaseModel):
    """Result of university email domain check."""

    allowed: bool
    uniId: str
    uniName: str
    shortName: str
    domain: str


class CustomCourseInput(BaseModel):
    """Student-submitted course missing from the university catalog."""

    code: str = Field(..., min_length=2, max_length=20)
    title: str = Field(..., min_length=2, max_length=120)
    department: str = Field(default="Computer Science", max_length=100)
    creditHours: int = Field(default=3, ge=1, le=6)


class OnboardingCompleteRequest(BaseModel):
    """Payload submitted when completing Phase 1 student onboarding."""

    name: str = Field(..., min_length=2, max_length=100)
    degree: str = Field(..., min_length=2, max_length=40)
    semester: int = Field(..., ge=1, le=12)
    sectionName: str = Field(..., min_length=1, max_length=20)
    courseIds: list[str] = Field(default_factory=list)
    customCourses: list[CustomCourseInput] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    goals: str = Field(default="", max_length=500)
    photoUrl: Optional[str] = Field(default=None, max_length=500)


class OnboardingCompleteResponse(BaseModel):
    """Confirmation returned after onboarding and section/community enrollment."""

    uid: str
    uniId: str
    uniName: str
    role: str
    degree: str
    semester: int
    sectionName: str
    courses: list[str]
    sectionIds: list[str]
    communityId: str
    onboarded: bool
