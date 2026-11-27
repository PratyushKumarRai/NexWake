"""
Remote PC: PC App Screenshot Renderer (tools/render_pc_app_screenshots.py)
Renders high-resolution 1280x720 screenshots of all PC App screens and dialogs
in both Light and Dark themes for visual acceptance verification.
"""

import os
import sys
from pathlib import Path

# Set Qt offscreen platform before creating QApplication
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSize, Qt

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))
OUTPUT_DIR = WORKSPACE_DIR / "docs" / "screenshots" / "pc_app"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

from pc_app.platforms.windows import WindowsWakeConfigurator
from pc_app.ui.theme import LIGHT_THEME, DARK_THEME
from pc_app.ui.main_window import PCMainWindow
from pc_app.ui.pages.rustdesk_page import PasswordDisplayDialog

PAGES = [
    (0, "pc_checklist"),
    (1, "pc_agent"),
    (2, "pc_rustdesk"),
    (3, "pc_server"),
    (4, "pc_esp32"),
    (5, "pc_test_wake")
]

def render_all_screenshots():
    app = QApplication.instance() or QApplication(sys.argv)

    configurator = WindowsWakeConfigurator()

    for theme, theme_name in [(LIGHT_THEME, "light"), (DARK_THEME, "dark")]:
        window = PCMainWindow(configurator=configurator, theme=theme)
        window.resize(1280, 720)
        window.show()

        for page_idx, name in PAGES:
            window.nav_list.setCurrentRow(page_idx)
            app.processEvents()

            pixmap = window.grab()
            out_file = OUTPUT_DIR / f"{name}_{theme_name}.png"
            pixmap.save(str(out_file), "PNG")
            print(f"  ✓ Saved: {out_file.name} ({pixmap.width()}x{pixmap.height()})")

        # Also capture Password Display Dialog
        dlg = PasswordDisplayDialog("k8X#9mQ$vL2!pZ5*", theme, window)
        dlg.show()
        app.processEvents()
        dlg_pixmap = dlg.grab()
        dlg_out = OUTPUT_DIR / f"pc_password_dialog_{theme_name}.png"
        dlg_pixmap.save(str(dlg_out), "PNG")
        print(f"  ✓ Saved: {dlg_out.name} ({dlg_pixmap.width()}x{dlg_pixmap.height()})")
        dlg.close()

        window.close()

    print("\n✓ All PC App screenshots generated successfully in docs/screenshots/pc_app/")

if __name__ == "__main__":
    render_all_screenshots()
