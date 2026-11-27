"""
Remote PC: Host Setup & Agent Management Application (pc_app/main.py)
Entry point for PC setup wizard, readiness checklist, and background tray lifecycle.
"""

import sys
import argparse
from pathlib import Path

# Ensure project root is always in sys.path regardless of working directory
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from pc_app.platforms import get_wake_configurator
from pc_app.ui.theme import LIGHT_THEME, DARK_THEME
from pc_app.ui.main_window import PCMainWindow

def run_app():
    parser = argparse.ArgumentParser(description="Remote PC - Host Setup & Management App")
    parser.add_argument("--theme", choices=["light", "dark"], default="light", help="Initial UI theme")
    parser.add_argument("--page", type=int, default=0, help="Initial page index (0=Checklist)")
    parser.add_argument("--minimized", action="store_true", help="Start minimized in system tray")
    parser.add_argument("--debug", action="store_true", help="Run with console debugging enabled")

    args = parser.parse_args()

    # Enable High DPI scaling
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    configurator = get_wake_configurator()
    theme = DARK_THEME if args.theme == "dark" else LIGHT_THEME

    try:
        window = PCMainWindow(configurator=configurator, theme=theme)
        if args.page > 0:
            window.nav_list.setCurrentRow(args.page)

        if not args.minimized:
            window.show()
            window.raise_()
            window.activateWindow()

        sys.exit(app.exec())
    except Exception as e:
        import traceback
        import os
        from PySide6.QtWidgets import QMessageBox
        err_text = traceback.format_exc()
        try:
            log_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "crash.log").write_text(err_text, encoding="utf-8")
        except Exception:
            pass
        QMessageBox.critical(None, "NexWake Host - Startup Error", f"A fatal error occurred during startup:\n\n{e}\n\nDetails saved to crash.log")
        sys.exit(1)

if __name__ == "__main__":
    run_app()
