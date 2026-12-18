import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

ROMAN_URDU = re.compile(
    r"\b(abhi|nahi|hain|karo|dekho|masla|bhejo|saare|aaj|pichhle|kul|nayi|"
    r"purane|halat|chahiye|pehle|baad|liye|sath|mein|kis|kon|kab|kitne|"
    r"kitni|mile|mili|aya|hoga|karna|dobara|saaf|likho|tadaad|cheezen|"
    r"tayyar|bhi|aur|wala|wali|samajh|asaan|mushkil|theek|sab)\b",
    re.IGNORECASE,
)


def test_website_copy_is_english_only():
    offenders = []
    files = sorted((ROOT / "frontend").glob("*.html")) + sorted(
        (ROOT / "frontend").rglob("*.js")
    )
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if ROMAN_URDU.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert offenders == []
