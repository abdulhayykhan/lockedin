"""Regression: profile prefill/cache and vault search placement."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_profile_academic_form_closed_and_prefilled_early():
    html = (ROOT / "frontend/profile.html").read_text()
    assert '<p id="a-status"' in html
    tail = html.split('<p id="a-status"', 1)[1]
    assert "</form>" in tail.split('id="cr-card"', 1)[0]
    js = (ROOT / "frontend/js/pages/profile.js").read_text()
    # Prefill runs right after profile load, before the slow panel loads.
    assert js.index("prefillAcademic(p);") < js.index("allSettled([loadCr()")
    assert "degreeSelect?.addEventListener" in js
    assert "semesterSelect?.addEventListener" in js


def test_unversioned_js_css_revalidate():
    config = json.loads((ROOT / "vercel.json").read_text())
    headers = {h["source"]: h["headers"][0]["value"] for h in config["headers"]}
    assert "no-cache" in headers["/js/:path*"]
    assert "no-cache" in headers["/css/:path*"]


def test_vault_search_inside_content_column_before_items():
    html = (ROOT / "frontend/vault.html").read_text()
    content = html.index('id="vault-content"')
    search = html.index("Search all your material")
    items = html.index('id="items-heading"')
    main_end = html.index("</main>")
    assert content < search < items < main_end
    css = (ROOT / "frontend/css/pages/vault.css").read_text()
    assert "#vault-search-form" in css
    assert "scroll-margin-bottom" in css
