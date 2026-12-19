from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _mobile_block(css: str) -> str:
    assert "@media (max-width: 720px)" in css
    return css.rsplit("@media (max-width: 720px)", 1)[1]


def test_mobile_compact_layer_keeps_touch_targets():
    base = (ROOT / "frontend/css/base.css").read_text(encoding="utf-8")
    components = (ROOT / "frontend/css/components.css").read_text(encoding="utf-8")
    base_mobile = _mobile_block(base)
    comp_mobile = _mobile_block(components)

    # Smaller type and chrome on phones, desktop rules untouched.
    assert "font-size: 0.9375rem" in base_mobile
    assert "--tabbar-h: 56px" in base_mobile
    assert ".card { padding: 0.85rem; }" in comp_mobile
    assert ".tab svg { width: 19px; height: 19px; }" in comp_mobile

    # Touch targets stay at least 44px and inputs stay 16px (iOS zoom).
    assert ".btn-small { min-height: 44px;" in comp_mobile
    assert ".input, .select { min-height: 44px;" in comp_mobile
    assert "font-size: 1rem" in components

    for page in ("dashboard", "finals", "home", "auth", "admin", "vault", "calendar", "study"):
        css = (ROOT / f"frontend/css/pages/{page}.css").read_text(encoding="utf-8")
        assert "@media (max-width: 720px)" in css, page
