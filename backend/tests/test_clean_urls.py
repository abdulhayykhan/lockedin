"""Regression tests: extensionless page routes must not 404 on Vercel.

Students type /dashboard, not /dashboard.html. vercel.json redirects each
extensionless page route (and its trailing-slash form) to the .html file,
while .html URLs, /api/*, assets, the service worker and the manifest keep
working through the existing service rewrites.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = [
    "dashboard", "vault", "calendar", "study", "section", "groups",
    "feed", "people", "rooms", "profile", "activity", "admin",
    "login", "onboarding", "privacy", "terms",
]


def _config():
    return json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))


def test_every_frontend_page_has_a_clean_route():
    redirects = {r["source"]: r["destination"] for r in _config()["redirects"]}
    for page in PAGES:
        assert (ROOT / "frontend" / f"{page}.html").exists(), page
        assert redirects[f"/{page}"] == f"/{page}.html"
        assert redirects[f"/{page}/"] == f"/{page}.html"


def test_clean_routes_do_not_shadow_api_or_assets():
    config = _config()
    sources = [r["source"] for r in config["redirects"]]
    assert not any(s.startswith("/api") for s in sources)
    assert "/sw.js" not in sources
    assert "/manifest.webmanifest" not in sources
    # Service rewrites stay: API to backend, everything else to frontend.
    rewrites = config["rewrites"]
    assert rewrites[0]["source"] == "/api/(.*)"
    assert rewrites[0]["destination"]["service"] == "backend"
    assert rewrites[-1]["destination"]["service"] == "frontend"
