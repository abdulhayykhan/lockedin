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


def test_ingest_calls_outlive_the_default_request_timeout():
    vault_js = (ROOT / "frontend/js/pages/vault.js").read_text()
    api_js = (ROOT / "frontend/js/lib/api.js").read_text()

    # Filing a large scanned PDF takes longer than the 30 second default,
    # so ingest, retry, and visibility widening get a longer budget and a
    # timeout reloads the list instead of reporting a false failure.
    assert "INGEST_TIMEOUT_MS = 180000" in vault_js
    assert vault_js.count("timeoutMs: INGEST_TIMEOUT_MS") == 3
    assert "timeoutError.isTimeout = true" in api_js
    assert "is still being filed" in vault_js
