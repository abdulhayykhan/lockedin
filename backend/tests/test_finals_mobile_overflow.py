"""Mobile overflow guards for Finals Prep hero and dashboard card.

Regression: the countdown pill used white-space: nowrap, so a long course
name ("Computer Organization and Assembly Language tomorrow") forced the
hero column wider than the card on phones and pushed the pace line out.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FINALS_CSS = (ROOT / "frontend/css/pages/finals.css").read_text()
DASHBOARD_CSS = (ROOT / "frontend/css/pages/dashboard.css").read_text()


def _rule(css: str, selector: str) -> str:
    start = css.index(selector + " {")
    return css[start : css.index("}", start)]


def test_finals_countdown_wraps_inside_card():
    rule = _rule(FINALS_CSS, ".finals-countdown")
    assert "white-space: nowrap" not in rule
    assert "white-space: normal" in rule
    assert "max-width: 100%" in rule
    assert "overflow-wrap: anywhere" in rule


def test_dashboard_countdown_wraps_inside_card():
    rule = _rule(DASHBOARD_CSS, ".finals-countdown")
    assert "white-space: nowrap" not in rule
    assert "white-space: normal" in rule
    assert "max-width: 100%" in rule
    assert "overflow-wrap: anywhere" in rule


def test_finals_hero_children_cannot_force_overflow():
    assert ".finals-hero-copy > * { min-width: 0; max-width: 100%; }" in FINALS_CSS
    assert ".finals-hero-copy .status-text { overflow-wrap: anywhere; }" in FINALS_CSS


def test_dashboard_pace_wraps():
    rule = _rule(DASHBOARD_CSS, ".finals-pace")
    assert "overflow-wrap: anywhere" in rule
