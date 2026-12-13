"""Schemas for multi-tenant universities, catalog, and student onboarding."""

import re
from typing import Optional
from pydantic import BaseModel, Field, field_validator

# One DNS label: letters, digits and inner hyphens, 1-63 characters.
_DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def email_domain(email: str) -> Optional[str]:
    """Return the lower-cased domain of a well-formed address, or None.

    Exactly one "@", a non-empty local part, and a domain of at least two valid labels
    (no empty, leading-hyphen or spaced labels, no trailing dot).
    """
    cleaned = (email or "").strip().lower()
    if cleaned.count("@") != 1:
        return None
    local, domain = cleaned.split("@")
    if not local or not domain or len(domain) > 253:
        return None
    labels = domain.split(".")
    if len(labels) < 2 or not all(_DNS_LABEL.match(label) for label in labels):
        return None
    return domain


def domain_candidates(domain: str) -> list[str]:
    """The domain and each parent with at least two labels, most specific first.

    "students.duet.edu.pk" -> ["students.duet.edu.pk", "duet.edu.pk", "edu.pk"].
    A university's own subdomains (student mail servers, campus or department hosts)
    belong to that university, so an address matches the longest listed domain it sits
    under. Bare TLDs are never candidates, and a listed domain only matches on a whole
    label boundary, so "evilduet.edu.pk" never matches "duet.edu.pk".
    """
    labels = domain.split(".")
    return [".".join(labels[i:]) for i in range(len(labels) - 1)]


class EmailValidateRequest(BaseModel):
    """Request to verify whether an email belongs to a listed university."""

    email: str = Field(..., min_length=5, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if email_domain(cleaned) is None:
            raise ValueError("Enter a full email address, like k231234@nu.edu.pk.")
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
    # Required only when the cohort does not exist yet: the student must
    # explicitly confirm creating a new section after seeing near matches.
    confirmNewSection: bool = False
    courseIds: list[str] = Field(default_factory=list, max_length=40)
    customCourses: list[CustomCourseInput] = Field(default_factory=list, max_length=40)
    skills: list[str] = Field(default_factory=list, max_length=30)
    interests: list[str] = Field(default_factory=list, max_length=30)
    goals: str = Field(default="", max_length=500)
    photoUrl: Optional[str] = Field(default=None, max_length=500)

    @field_validator("skills", "interests")
    @classmethod
    def _bounded_terms(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for term in v:
            clean = " ".join(str(term).split())[:60]
            if clean and clean not in out:
                out.append(clean)
        return out

    @field_validator("photoUrl")
    @classmethod
    def _https_photo(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        clean = v.strip()
        # Rendered as an <img src> for classmates: https only, never
        # javascript:/data:/protocol-relative URLs.
        if not clean.lower().startswith("https://") or " " in clean:
            raise ValueError("Photo URL must be an https link.")
        return clean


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
    # Cohort the student joined, and how many members it had before them.
    cohortName: str = ""
    sectionMemberCount: int = 0
    createdNewSection: bool = False


class AcademicUpdateRequest(BaseModel):
    """Correction of degree, semester, section, and courses from Profile."""

    degree: str = Field(..., min_length=2, max_length=40)
    semester: int = Field(..., ge=1, le=12)
    sectionName: str = Field(..., min_length=1, max_length=20)
    confirmNewSection: bool = False
    courseIds: list[str] = Field(default_factory=list, max_length=40)
    customCourses: list[CustomCourseInput] = Field(default_factory=list, max_length=40)


class AcademicUpdateResponse(BaseModel):
    """Result of an academic correction, including membership changes."""

    degree: str
    semester: int
    sectionName: str
    cohortName: str
    courses: list[str]
    sectionIds: list[str]
    joinedSectionIds: list[str]
    leftSectionIds: list[str]
    # Sections the student led as CR and no longer leads after leaving.
    crSectionsLeft: list[str]
    role: str
    sectionMemberCount: int
    createdNewSection: bool
