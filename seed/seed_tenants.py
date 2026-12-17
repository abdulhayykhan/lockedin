"""Seed all 13 Karachi v1.0 universities and their communities.

Production starts clean: no demo students, sample files, or pre-seeded
course catalogs. Universities are config-ready from seed/universities.json,
and students create their own courses during onboarding. Dawood UET sections are pre-seeded as a select-only catalog.
Dawood University of Engineering & Technology (DUET) is the phase-1 pilot
university.
"""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import get_db  # noqa: E402
from app.services.academic import duet_section_catalog_entries  # noqa: E402


def seed_tenants() -> dict[str, int]:
    """Seed universities and university communities into Firestore."""
    db = get_db()
    uni_path = Path(__file__).resolve().parent / "universities.json"
    universities = json.loads(uni_path.read_text(encoding="utf-8"))

    uni_count = 0

    for uni in universities:
        uni_id = uni["id"]
        uni_ref = db.collection("universities").document(uni_id)
        uni_ref.set(
            {
                "uniId": uni_id,
                "name": uni["name"],
                "shortName": uni["shortName"],
                "domains": uni["domains"],
                "departments": uni["departments"],
                "degrees": uni["degrees"],
                "minAttendancePct": uni.get("minAttendancePct", 75),
                "demoSeeded": False,
            },
            merge=True,
        )
        uni_count += 1

        # Create/ensure university community document
        db.collection("communities").document(f"uni-{uni_id}").set(
            {
                "uniId": uni_id,
                "type": "university",
                "name": f"{uni['shortName']} Community",
                "description": f"Official campus community for {uni['name']}",
            },
            merge=True,
        )

    duet_ref = db.collection("universities").document("dawood-uet")
    entries = duet_section_catalog_entries()
    for entry in entries:
        duet_ref.collection("sectionCatalog").document(entry["id"]).set(
            entry, merge=True
        )

    return {
        "universities": uni_count,
        "duetSectionCatalog": len(entries),
    }


if __name__ == "__main__":
    counts = seed_tenants()
    print("SEED_TENANTS_OK:", json.dumps(counts))
