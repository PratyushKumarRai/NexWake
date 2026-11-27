import os
import sys
import time
from pathlib import Path

# Add project root
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))
sys.path.insert(0, str(WORKSPACE_DIR / "laptop"))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from remotepc.core.models import (
    DeviceState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult, ESPState
)
from remotepc.core.config_store import ConfigStore
from laptop.ui.theme import LIGHT_THEME, DARK_THEME
from laptop.app import LaptopDashboardWindow

def capture_screenshots():
    app = QApplication.instance() or QApplication(sys.argv)

    artifact_dir = WORKSPACE_DIR / "screenshots"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir = WORKSPACE_DIR / "screenshots"
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    win = LaptopDashboardWindow()
    # Switch to Dashboard view
    win.stack.setCurrentIndex(1)
    win.show()

    # Simulate PC Online & ESP32 Online telemetry
    now = time.time()
    esp = ESPStatus.from_data("online", received_at=now)
    win._on_esp_status(esp)

    # Set PC telemetry
    hb = PCHeartbeat(
        state="online",
        cpu_percent=14.2,
        ram_percent=42.8,
        uptime_seconds=86400 * 2 + 3600 * 5,
        rustdesk_id="987654321",
        received_at=now,
        raw_payload='{"state":"online"}'
    )
    win.card_cpu.update_data("14%", "4 cores active", win.theme)
    win.card_ram.update_data("43%", "6.9 / 16.0 GB", win.theme)
    win.card_uptime.update_data("2d 5h", "Booted Nov 17", win.theme)

    res = SystemStateResult(
        state=DeviceState.ON,
        title="Desktop PC is On",
        pill_label="Online",
        pill_style="success",
        icon_name="check_circle",
        primary_action_label="Connect",
        primary_action_enabled=True,
        hint_text="Windows is booted and ready for remote desktop."
    )
    win._on_state_evaluated(res)
    win.stats_container.setVisible(True)
    win.off_banner.setVisible(False)
    win.btn_main_action.setText("Connect")

    app.processEvents()

    # Capture 1: Light Mode
    win.apply_theme(LIGHT_THEME)
    app.processEvents()
    time.sleep(0.5)
    app.processEvents()

    pix_light = win.grab()
    path_light_art = artifact_dir / "screenshot_laptop_light_online.png"
    path_light_repo = screenshots_dir / "screenshot_laptop_light_online.png"
    pix_light.save(str(path_light_art), "PNG")
    pix_light.save(str(path_light_repo), "PNG")
    print(f"Saved light mode screenshot to: {path_light_art}")

    # Capture 2: Dark Mode
    win.apply_theme(DARK_THEME)
    app.processEvents()
    time.sleep(0.5)
    app.processEvents()

    pix_dark = win.grab()
    path_dark_art = artifact_dir / "screenshot_laptop_dark_online.png"
    path_dark_repo = screenshots_dir / "screenshot_laptop_dark_online.png"
    pix_dark.save(str(path_dark_art), "PNG")
    pix_dark.save(str(path_dark_repo), "PNG")
    print(f"Saved dark mode screenshot to: {path_dark_art}")

    win.close()
    print("Screenshots captured successfully!")

if __name__ == "__main__":
    capture_screenshots()
