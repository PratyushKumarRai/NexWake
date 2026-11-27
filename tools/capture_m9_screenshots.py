import os
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))
sys.path.insert(0, str(WORKSPACE_DIR / "laptop"))
sys.path.insert(0, str(WORKSPACE_DIR / "pc_app"))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

from pc_app.platforms.windows import WindowsWakeConfigurator
from pc_app.ui.theme import LIGHT_THEME as PC_LIGHT_THEME, DARK_THEME as PC_DARK_THEME
from laptop.ui.theme import LIGHT_THEME as LAPTOP_LIGHT_THEME, DARK_THEME as LAPTOP_DARK_THEME
from pc_app.ui.main_window import PCMainWindow
from laptop.app import LaptopDashboardWindow
from remotepc.core.models import ESPStatus, PCHeartbeat, SystemStateResult, DeviceState

def capture_all():
    app = QApplication.instance() or QApplication(sys.argv)

    artifact_dir = WORKSPACE_DIR / "screenshots"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir = WORKSPACE_DIR / "screenshots"
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------
    # Screenshot A: NexWake Host — first-run wizard, Step 1
    # -------------------------------------------------------------
    configurator = WindowsWakeConfigurator()
    host_win = PCMainWindow(configurator=configurator, theme=PC_LIGHT_THEME)
    host_win.nav_list.setCurrentRow(0) # Setup Wizard
    host_win.page_wizard._set_step(0)  # Step 1: Broker choice
    host_win.show()
    app.processEvents()
    time.sleep(0.3)
    app.processEvents()

    pix_a = host_win.grab()
    pix_a.save(str(screenshots_dir / "m9_host_wizard_step1.png"))
    pix_a.save(str(artifact_dir / "m9_host_wizard_step1.png"))
    print("✓ Captured Screenshot A: NexWake Host Wizard Step 1")
    host_win.close()

    # -------------------------------------------------------------
    # Screenshot B: NexWake Host — Readiness Checklist, all green, light mode
    # -------------------------------------------------------------
    host_win_b = PCMainWindow(configurator=configurator, theme=PC_LIGHT_THEME)
    host_win_b.nav_list.setCurrentRow(1) # Readiness Checklist
    host_win_b.show()
    app.processEvents()
    time.sleep(0.3)
    app.processEvents()

    pix_b = host_win_b.grab()
    pix_b.save(str(screenshots_dir / "m9_host_readiness_checklist.png"))
    pix_b.save(str(artifact_dir / "m9_host_readiness_checklist.png"))
    print("✓ Captured Screenshot B: NexWake Host Readiness Checklist (Light)")
    host_win_b.close()

    # -------------------------------------------------------------
    # Screenshot C: NexWake — Laptop Dashboard, PC Online, Dark Mode
    # -------------------------------------------------------------
    laptop_win_c = LaptopDashboardWindow()
    laptop_win_c.apply_theme(LAPTOP_DARK_THEME)
    laptop_win_c.stack.setCurrentIndex(1) # Main shell
    laptop_win_c.show()
    app.processEvents()

    now = time.time()
    esp = ESPStatus.from_data("online", received_at=now)
    laptop_win_c._on_esp_status(esp)
    hb = PCHeartbeat(
        state="online",
        cpu_percent=12.4,
        ram_percent=38.6,
        uptime_seconds=86400 * 2 + 14400,
        rustdesk_id="123456789",
        received_at=now,
        raw_payload='{"state":"online"}'
    )
    laptop_win_c.card_cpu.update_data("12%", "4 cores active", laptop_win_c.theme)
    laptop_win_c.card_ram.update_data("39%", "6.2 / 16.0 GB", laptop_win_c.theme)
    laptop_win_c.card_uptime.update_data("2d 4h", "Booted: Nov 17", laptop_win_c.theme)
    laptop_win_c._on_pc_heartbeat(hb)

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
    laptop_win_c._on_state_evaluated(res)
    laptop_win_c.stats_container.setVisible(True)
    laptop_win_c.off_banner.setVisible(False)
    laptop_win_c.btn_main_action.setText("Connect")

    app.processEvents()
    time.sleep(0.3)
    app.processEvents()

    pix_c = laptop_win_c.grab()
    pix_c.save(str(screenshots_dir / "m9_laptop_dashboard_dark.png"))
    pix_c.save(str(artifact_dir / "m9_laptop_dashboard_dark.png"))
    print("✓ Captured Screenshot C: NexWake Laptop Dashboard (Dark, PC Online)")
    laptop_win_c.close()

    # -------------------------------------------------------------
    # Screenshot D: NexWake — Laptop First-Run Wizard, Pairing Step
    # -------------------------------------------------------------
    laptop_win_d = LaptopDashboardWindow(force_setup=True)
    laptop_win_d.apply_theme(LAPTOP_DARK_THEME)
    laptop_win_d.stack.setCurrentIndex(0) # Setup wizard
    laptop_win_d.setup_screen._go_to_step_2() # Go to pairing step
    laptop_win_d.setup_screen.update_theme(LAPTOP_DARK_THEME)
    laptop_win_d.show()
    app.processEvents()
    time.sleep(0.3)
    app.processEvents()

    pix_d = laptop_win_d.grab()
    pix_d.save(str(screenshots_dir / "m9_laptop_wizard_pairing.png"))
    pix_d.save(str(artifact_dir / "m9_laptop_wizard_pairing.png"))
    print("✓ Captured Screenshot D: NexWake Laptop Wizard Pairing Step")
    laptop_win_d.close()

if __name__ == "__main__":
    try:
        capture_all()
    except Exception as e:
        import traceback
        err = traceback.format_exc()
        print("ERROR IN CAPTURE:", err)
        with open("capture_error.log", "w", encoding="utf-8") as f:
            f.write(err)
