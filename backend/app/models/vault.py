"""Schemas for the Academic Vault: API payloads and agent outputs."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

Category = Literal[
    "lecture",
    "slides",
    "notes",
    "outline",
    "assignment",
    "lab",
    "past_paper",
    "reading",
    "other",
]
ItemKind = Literal["file", "link", "note"]
Visibility = Literal["private", "section", "university", "public"]

MAX_WEEK = 16
MAX_NOTE_CHARS = 50_000


# ---------------------------------------------------------------- Agent outputs


class OrganizerResult(BaseModel):
    """Organizer agent output: where the item is filed and how it is labelled."""

    courseId: Optional[str] = Field(default=None, description="One of the student's course ids, or null if unsure.")
    week: Optional[int] = Field(default=None, description="Teaching week 1-16, or null if unknown.")
    title: str = Field(description="Short human title, at most 80 characters.")
    tags: list[str] = Field(default_factory=list, description="Up to 6 lowercase topic tags.")
    category: Category = Field(description="What kind of material this is.")
    confidence: float = Field(default=0.5, description="0 to 1 confidence in the course and week.")
    reason: str = Field(default="", description="One short sentence explaining the choice.")

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = " ".join(v.split())
        return (v[:80] or "Untitled").strip()

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        clean: list[str] = []
        for tag in v:
            t = " ".join(str(tag).lower().split())[:30]
            if t and t not in clean:
                clean.append(t)
        return clean[:6]

    @field_validator("week")
    @classmethod
    def _week(cls, v: Optional[int]) -> Optional[int]:
        return v if v is not None and 1 <= v <= MAX_WEEK else None

    @field_validator("confidence")
    @classmethod
    def _confidence(cls, v: float) -> float:
        return min(max(v, 0.0), 1.0)


class Flashcard(BaseModel):
    question: str
    answer: str


class LectureDigestResult(BaseModel):
    """Lecture Digest agent output."""

    summary: str = Field(description="Plain-language summary, at most 150 words.")
    keyPoints: list[str] = Field(default_factory=list, description="Up to 8 key points.")
    flashcards: list[Flashcard] = Field(default_factory=list, description="Up to 10 question/answer flashcards.")

    @model_validator(mode="after")
    def _limits(self) -> "LectureDigestResult":
        self.summary = self.summary.strip()[:1500]
        self.keyPoints = [p.strip()[:300] for p in self.keyPoints if p.strip()][:8]
        self.flashcards = [
            Flashcard(question=f.question.strip()[:300], answer=f.answer.strip()[:500])
            for f in self.flashcards
            if f.question.strip() and f.answer.strip()
        ][:10]
        return self


class WeeklyTopic(BaseModel):
    week: int
    topic: str


class GradingWeight(BaseModel):
    component: str
    weightPct: float


class Assessment(BaseModel):
    title: str
    type: Literal["quiz", "assignment", "midterm", "final", "project", "lab", "presentation", "other"] = "other"
    date: Optional[str] = Field(default=None, description="YYYY-MM-DD if stated, else null.")
    week: Optional[int] = None
    weightPct: Optional[float] = None


class Instructor(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    office: Optional[str] = None
    officeHours: Optional[str] = None


class OutlineParserResult(BaseModel):
    """Outline Parser agent output."""

    courseTitle: Optional[str] = None
    instructor: Instructor = Field(default_factory=Instructor)
    weeklyTopics: list[WeeklyTopic] = Field(default_factory=list)
    gradingWeights: list[GradingWeight] = Field(default_factory=list)
    assessments: list[Assessment] = Field(default_factory=list)

    @model_validator(mode="after")
    def _limits(self) -> "OutlineParserResult":
        self.weeklyTopics = [w for w in self.weeklyTopics if 1 <= w.week <= MAX_WEEK][:MAX_WEEK]
        self.gradingWeights = [g for g in self.gradingWeights if 0 <= g.weightPct <= 100][:20]
        self.assessments = self.assessments[:40]
        return self


# ---------------------------------------------------------------- API payloads


class IngestRequest(BaseModel):
    """A file, link or note added to the vault."""

    kind: ItemKind
    storagePath: Optional[str] = Field(default=None, max_length=600)
    contentHash: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    fileName: Optional[str] = Field(default=None, max_length=255)
    mimeType: Optional[str] = Field(default=None, max_length=150)
    sizeBytes: Optional[int] = Field(default=None, ge=0)
    url: Optional[HttpUrl] = None
    title: Optional[str] = Field(default=None, max_length=120)
    text: Optional[str] = Field(default=None, max_length=MAX_NOTE_CHARS)
    courseId: Optional[str] = Field(default=None, max_length=60, description="Folder the student uploaded into, if any.")
    visibility: Literal["private", "section", "public"] = "private"
    sectionId: Optional[str] = Field(default=None, max_length=120)
    sectionScope: Literal["own", "all"] = "own"
    week: Optional[int] = Field(default=None, ge=1, le=MAX_WEEK)

    @model_validator(mode="after")
    def _required_fields(self) -> "IngestRequest":
        if self.kind == "file" and not (self.storagePath and self.fileName and self.mimeType):
            raise ValueError("File items need storagePath, fileName and mimeType.")
        if self.kind == "link" and not self.url:
            raise ValueError("Link items need a url.")
        if self.kind == "note" and not (self.text and self.text.strip()):
            raise ValueError("Note items need text.")
        return self


class MoveRequest(BaseModel):
    """Move (refile) or rename a vault item. ``courseId: null`` means Unsorted."""

    courseId: Optional[str] = Field(default=None, max_length=60)
    week: Optional[int] = Field(default=None, ge=1, le=MAX_WEEK)
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
