from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_toasts_render_above_modal_dialogs_on_every_page():
    ui_js = (ROOT / "frontend/js/lib/ui.js").read_text(encoding="utf-8")
    components_css = (ROOT / "frontend/css/components.css").read_text(
        encoding="utf-8"
    )

    # Native modal dialogs live in the browser top layer, so no z-index on a
    # body-level toast can beat them. The shared showToast helper must host
    # the container inside the open modal dialog instead, and follow dialogs
    # that open or close while a toast is on screen.
    assert 'document.querySelectorAll("dialog:modal")' in ui_js
    assert "placeToastContainer(container)" in ui_js
    assert "host.appendChild(container)" in ui_js
    assert "new MutationObserver" in ui_js
    assert 'attributeFilter: ["open"]' in ui_js
    assert "document.body.appendChild(container)" not in ui_js

    # The container also outranks every ordinary page layer.
    toast_block = components_css.split(".toast-container {", 1)[1].split("}", 1)[0]
    assert "z-index: 1000" in toast_block
