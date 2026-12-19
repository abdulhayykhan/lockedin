from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRIVE_URL = (
    "https://drive.google.com/drive/folders/"
    "1TsMhbKJCMl02MP4W8P5vHerMsGNgZ4dq?usp=drive_link"
)


def test_drive_nav_link_opens_exact_folder_in_new_tab():
    ui = (ROOT / "frontend/js/lib/ui.js").read_text(encoding="utf-8")

    assert DRIVE_URL in ui
    assert 'text: "Drive ↗"' in ui
    assert 'target: "_blank"' in ui
    assert 'rel: "noopener noreferrer"' in ui
    assert "addDriveNavLink();" in ui
    assert 'document.querySelector(".app-sidebar .nav-group")' in ui
    assert 'document.querySelector("#more-sheet .sheet-grid")' in ui


def test_finals_prep_nav_link_has_graduation_cap_icon():
    ui = (ROOT / "frontend/js/lib/ui.js").read_text(encoding="utf-8")
    guard = (ROOT / "frontend/js/lib/guard.js").read_text(encoding="utf-8")

    assert "FINALS_PREP_ICON_PATHS" in ui
    assert '"M2 9l10-5 10 5-10 5Z"' in ui
    assert guard.count("createNavIcon(FINALS_PREP_ICON_PATHS)") == 2
    assert guard.count('createEl("span", { text: "Finals Prep" })') == 2
