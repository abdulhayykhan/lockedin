"""Regression tests: extensionless page routes must not 404 on Vercel.

Students type /dashboard, not /dashboard.html. The frontend service
rewrites each extensionless page route (and its trailing-slash form) to
the .html file, so the clean URL stays in the address bar instead of
redirecting to the .html URL. The .html URLs themselves, /api/*, assets,
the service worker and the manifest keep working through the existing
top-level service rewrites. Service-scoped rewrites run after the
top-level rewrite selects the frontend service, per the Vercel services
routing model; a service destination path would not reshape the path.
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


def test_every_frontend_page_has_a_clean_route_rewrite():
    rewrites = {
        r["source"]: r["destination"]
        for r in _config()["services"]["frontend"]["rewrites"]
    }
    for page in PAGES:
        assert (ROOT / "frontend" / f"{page}.html").exists(), page
        assert rewrites[f"/{page}"] == f"/{page}.html"
        assert rewrites[f"/{page}/"] == f"/{page}.html"
    # No page route is left as a top-level redirect to the .html URL.
    top_redirects = _config().get("redirects", [])
    assert not any(
        r["destination"].endswith(".html") for r in top_redirects
    ), top_redirects


def test_clean_routes_do_not_shadow_api_or_assets():
    config = _config()
    sources = [r["source"] for r in config["services"]["frontend"]["rewrites"]]
    assert not any(s.startswith("/api") for s in sources)
    assert "/sw.js" not in sources
    assert "/manifest.webmanifest" not in sources
    # Top-level service rewrites stay: API to backend first, everything
    # else to the frontend service, which then applies the page rewrites.
    rewrites = config["rewrites"]
    assert rewrites[0]["source"] == "/api/(.*)"
    assert rewrites[0]["destination"]["service"] == "backend"
    assert rewrites[-1]["destination"]["service"] == "frontend"
