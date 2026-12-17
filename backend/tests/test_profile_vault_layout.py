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


def test_versioned_js_css_cached_immutable():
    """Every JS/CSS URL is versioned (?v=), including module imports, so the
    CDN/browser may cache them immutably; a version bump is a new URL."""
    import re

    config = json.loads((ROOT / "vercel.json").read_text())
    headers = {h["source"]: h["headers"][0]["value"] for h in config["headers"]}
    assert "immutable" in headers["/js/:path*"]
    assert "immutable" in headers["/css/:path*"]
    unversioned = []
    for js_path in (ROOT / "frontend/js").rglob("*.js"):
        for ref in re.findall(r'(?:from\s+|import\s*\(\s*)"(\.{1,2}/[^"]+\.js[^"]*)"', js_path.read_text()):
            if "?v=" not in ref:
                unversioned.append(f"{js_path.name}: {ref}")
    assert unversioned == []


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


def test_frontend_assets_are_versioned_against_stale_cache():
    """Entry JS/CSS carry ?v= so a browser holding stale-while-revalidate
    copies from before the no-cache header change cannot run old page JS
    against new HTML (the delete-form null addEventListener bug)."""
    import re

    unversioned = []
    for html_path in (ROOT / "frontend").glob("*.html"):
        for ref in re.findall(r'(?:src|href)="((?:js|css)/[^"]+)"', html_path.read_text()):
            if "?v=" not in ref:
                unversioned.append(f"{html_path.name}: {ref}")
    assert unversioned == []


def test_profile_dom_contract():
    """Every getElementById in profile.js exists in profile.html, is
    dynamically created by the same module, or is optional-chained."""
    import re

    html_ids = set(re.findall(r'id="([^"]+)"', (ROOT / "frontend/profile.html").read_text()))
    js = (ROOT / "frontend/js/pages/profile.js").read_text()
    # IDs the module itself creates at runtime (push panel, semester report).
    dynamic = set(re.findall(r'id:\s*"([^"]+)"', js)) | set(
        re.findall(r'\.id\s*=\s*"([^"]+)"', js)
    )
    missing = []
    for match in re.finditer(r'getElementById\("([^"]+)"\)(\?\.)?', js):
        element_id, guarded = match.group(1), match.group(2)
        if element_id not in html_ids and element_id not in dynamic and not guarded:
            missing.append(element_id)
    assert missing == []
    # The removed account-deletion form must never be referenced again.
    assert "delete-form" not in js
    assert "delete-form" not in (ROOT / "frontend/profile.html").read_text()
