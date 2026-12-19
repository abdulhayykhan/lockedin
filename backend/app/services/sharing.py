"""Vault sharing audience rules.

Section visibility has two scopes:

- ``own``: only members of the exact course section stored on the item.
- ``all``: members of any section for the same course in the same degree
  and semester at the same university.

Items created before the scope choice existed have no ``sectionScope``
field. They keep their original meaning, ``own``, everywhere except the
curated Finals Prep pack, where section-shared pack material was already
available across sections before this choice existed. An explicit ``own``
choice is always respected, including in Finals Prep.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

SECTION_SCOPES = ("own", "all")


def normalize_section_scope(value: Any, visibility: str) -> Optional[str]:
    """Stored scope for a visibility value; None outside Section sharing."""
    if visibility != "section":
        return None
    return value if value in SECTION_SCOPES else "own"


def section_scope_of(data: dict[str, Any]) -> Optional[str]:
    """Explicit scope, None for legacy, or "invalid" for a corrupt value."""
    if "sectionScope" not in data or data.get("sectionScope") is None:
        return None
    value = data.get("sectionScope")
    return value if value in SECTION_SCOPES else "invalid"


def _cohort_parts(section_id: Any, course_id: Any) -> Optional[tuple[str, int]]:
    """(degree, semester) parsed from a course-section id, if possible."""
    section = str(section_id or "")
    course = str(course_id or "")
    if not section or not course or not section.endswith("-" + course):
        return None
    cohort = section[: -len(course) - 1]
    match = re.fullmatch(r"(.+)-(\d{1,2})[A-Za-z0-9]+", cohort)
    if not match:
        return None
    return match.group(1).upper(), int(match.group(2))


def can_access_section_item(
    data: dict[str, Any],
    *,
    member_section_ids: Iterable[str],
    finals_pack_legacy: bool = False,
) -> bool:
    """Whether a viewer may access a Section-visibility vault item.

    ``member_section_ids`` must already be reconciled membership (profile
    and section roster agree), never raw profile claims. The caller is
    responsible for university isolation and block checks.
    """
    if data.get("visibility") != "section":
        return False
    members = set(member_section_ids or [])
    if data.get("sectionId") in members:
        return True

    scope = section_scope_of(data)
    if scope in ("own", "invalid"):
        return False
    if scope is None and not finals_pack_legacy:
        return False

    # All sections of this course: the viewer must be a reconciled member
    # of a section for the same course, in the same degree and semester.
    course_id = data.get("courseId")
    target = _cohort_parts(data.get("sectionId"), course_id)
    if target is None:
        return False
    for section_id in members:
        if _cohort_parts(section_id, course_id) == target:
            return True
    return False


def can_access_finals_material(
    data: dict[str, Any], *, member_section_ids: Iterable[str]
) -> bool:
    """Section-material access inside the curated Finals Prep pack.

    Pack eligibility already proves the viewer is in the pack degree and
    semester. All-sections items and legacy pack items (shared before the
    scope choice existed, when pack material already crossed sections)
    are available to eligible students. An explicit own-section choice
    is respected: only exact section members may open it.
    """
    if data.get("visibility") != "section":
        return False
    scope = section_scope_of(data)
    if scope == "own":
        return data.get("sectionId") in set(member_section_ids or [])
    return scope in (None, "all")
