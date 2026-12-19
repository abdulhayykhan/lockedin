"""Seed the curated Finals Prep pack for DUET BSAI semester 5.

Idempotent: an existing pack is never overwritten, so topics appended by
an admin in the live pack survive re-running this seed. The pack content
lives in backend/app/data/finals_prep_bsai5.json.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import get_db  # noqa: E402
from app.services import finals_prep  # noqa: E402


def main() -> None:
    result = finals_prep.ensure_pack_seeded(get_db())
    pack = finals_prep.seed_pack()
    topics = sum(len(c["topics"]) for c in pack["courses"])
    questions = sum(len(c["questions"]) for c in pack["courses"])
    print(f"{result} courses={len(pack['courses'])} topics={topics} questions={questions}")


if __name__ == "__main__":
    main()
