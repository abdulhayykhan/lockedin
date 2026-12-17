"""Regression tests: landing CTAs must reflect the signed-in state.

A signed-in student landing on index.html used to see "Sign in" everywhere
because home.js never checked Firebase Auth. The CTAs are now tagged with
data-auth-cta and home.js resolves auth lazily in the background.
"""

from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _read(rel: str) -> str:
    return (FRONTEND / rel).read_text(encoding="utf-8")


def test_landing_ctas_are_tagged_for_auth_state():
    html = _read("index.html")
    assert 'data-auth-cta="nav"' in html
    assert 'data-auth-cta="hero"' in html
    assert 'data-auth-cta="cta"' in html
    assert "data-auth-note" in html
    # Signed-out default stays in the HTML for no-JS and first paint.
    assert ">Sign in</a>" in html
    assert "Sign in with university email" in html


def test_home_js_resolves_auth_and_routes_each_state():
    js = _read("js/pages/home.js")
    assert "onAuthStateChanged" in js
    # Onboarded students go to the dashboard, not back to login.
    assert 'href: "dashboard.html"' in js
    assert '"Open app"' in js
    assert '"Open your dashboard"' in js
    # Signed-in but not onboarded goes to onboarding.
    assert 'href: "onboarding.html"' in js
    assert "profile?.onboarded" in js
    # Signed out keeps the sign-in CTAs.
    assert 'href: "login.html"' in js
    assert '"Sign in with university email"' in js


def test_home_js_auth_failure_falls_back_to_sign_in():
    js = _read("js/pages/home.js")
    # Import failure and a hung auth check both restore signed-out CTAs
    # instead of leaving dimmed buttons or a wrong state.
    assert "showSignedOutCtas" in js
    assert ".catch(" in js
    assert "setTimeout(showSignedOutCtas" in js
    # No unsafe rendering sinks in the new code path.
    assert "innerHTML" not in js
