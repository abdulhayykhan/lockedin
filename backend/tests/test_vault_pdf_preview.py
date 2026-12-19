from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_large_pdf_preview_is_lazy_and_summary_comes_first():
    vault_js = (ROOT / "frontend/js/pages/vault.js").read_text()
    vault_html = (ROOT / "frontend/vault.html").read_text()

    assert "LARGE_PDF_PREVIEW_BYTES = 5 * 1024 * 1024" in vault_js
    assert "renderLargePdfPrompt(item)" in vault_js
    assert "The preview is not loaded automatically" in vault_js
    assert "Load preview" in vault_js
    assert "Open PDF" in vault_js
    assert "signedUrlCache" in vault_js
    assert vault_html.index('id="dialog-digest"') < vault_html.index('id="dialog-preview"')
