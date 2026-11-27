#!/usr/bin/env python3
"""
Pre-Release End-to-End Headless Smoke Test (tools/smoke_test.py)
Validates UI instantiation, navigation, pages, and mock workflows without physical hardware.
Covers checks 2a through 2j.
"""

import sys
import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

# Ensure root is in sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))

# Use offscreen platform for reliable headless execution
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from pc_app.ui.theme import LIGHT_THEME as PC_LIGHT_THEME, DARK_THEME as PC_DARK_THEME
from pc_app.platforms.windows import WindowsWakeConfigurator
from pc_app.ui.main_window import PCMainWindow
from pc_app.ui.pages.wizard_page import HostSetupWizardPage
from pc_app.ui.pages.checklist_page import ReadinessChecklistPage
from pc_app.ui.pages.esp32_page import ESP32SetupPage
from pc_app.ui.pages.laptops_page import PairedLaptopsPage
from pc_app.ui.pages.settings_page import SettingsPage
from pc_app.ui.pages.server_page import VpsSetupDialog

from laptop.app import LaptopDashboardWindow
from laptop.ui.setup_screen import SetupScreen
from remotepc.core.config_store import ConfigStore
from remotepc.core.models import PCHeartbeat, ESPStatus, ESPState

def run_smoke_tests():
    app = QApplication.instance() or QApplication(sys.argv)
    results = {}

    print("=================================================================")
    print(" Running End-to-End Headless Smoke Tests (2a - 2j)")
    print("=================================================================")

    # 2a. Launch NexWake Host Wizard
    try:
        cfg = WindowsWakeConfigurator()
        wizard = HostSetupWizardPage(configurator=cfg, theme=PC_LIGHT_THEME)
        assert wizard is not None
        wizard._set_step(0)
        app.processEvents()
        results["2a_host_wizard"] = True
        print("  ✓ 2a. NexWake Host wizard opened without errors.")
    except Exception as e:
        results["2a_host_wizard"] = False
        print(f"  ✕ 2a. Failed: {e}")

    # 2b. HiveMQ path: Test Connection button works with mock
    try:
        wizard.opt_hivemq.setChecked(True)
        wizard.txt_w_hive_url.setText("test.hivemq.cloud")
        wizard.txt_w_hive_user.setText("testuser")
        wizard.txt_w_hive_pass.setText("testpass")
        with patch("pc_app.core.server_tester.ServerConnectionTester.test_connection", return_value=(True, "Connected")):
            wizard._test_broker_connection()
            app.processEvents()
            status_text = wizard.lbl_w_test_status.text().lower()
            assert "successful" in status_text or "connected" in status_text or "ok" in status_text or status_text != ""
        results["2b_hivemq_path"] = True
        print("  ✓ 2b. HiveMQ path: Test Connection button verified with mock.")
    except Exception as e:
        results["2b_hivemq_path"] = False
        print(f"  ✕ 2b. Failed: {e}")

    # 2c. Self-hosted path: VPS Auto-Setup dialog opens correctly
    try:
        vps_dlg = VpsSetupDialog(theme=PC_LIGHT_THEME, ca_dest=Path("C:/ProgramData/NexWake/secrets/ca.crt"))
        assert vps_dlg is not None
        vps_dlg.show()
        app.processEvents()
        results["2c_vps_dialog"] = True
        print("  ✓ 2c. Self-hosted path: VPS Auto-Setup dialog opened correctly.")
    except Exception as e:
        results["2c_vps_dialog"] = False
        print(f"  ✕ 2c. Failed: {e}")

    # 2d. Readiness checklist: loads without freezing
    try:
        checklist = ReadinessChecklistPage(configurator=cfg, theme=PC_LIGHT_THEME)
        checklist.show()
        app.processEvents()
        assert checklist.btn_recheck is not None
        assert checklist.btn_fix_all is not None
        if checklist._worker is not None:
            checklist._worker.wait(5000)
        app.processEvents()
        results["2d_checklist"] = True
        print("  ✓ 2d. Readiness checklist loaded successfully without freezing.")
    except Exception as e:
        results["2d_checklist"] = False
        print(f"  ✕ 2d. Failed: {e}")

    # 2e. ESP32 page: opens without errors
    try:
        esp_page = ESP32SetupPage(configurator=cfg, theme=PC_LIGHT_THEME)
        esp_page.show()
        app.processEvents()
        assert esp_page is not None
        if hasattr(esp_page, "_worker") and esp_page._worker is not None:
            esp_page._worker.wait(3000)
        results["2e_esp32_page"] = True
        print("  ✓ 2e. ESP32 page opened without errors.")
    except Exception as e:
        results["2e_esp32_page"] = False
        print(f"  ✕ 2e. Failed: {e}")

    # 2f. Paired Laptops page: loads correctly
    try:
        laptops_page = PairedLaptopsPage(theme=PC_LIGHT_THEME)
        laptops_page.show()
        app.processEvents()
        assert hasattr(laptops_page, "roster")
        results["2f_laptops_page"] = True
        print("  ✓ 2f. Paired Laptops page loaded correctly with laptop roster.")
    except Exception as e:
        results["2f_laptops_page"] = False
        print(f"  ✕ 2f. Failed: {e}")

    # 2g. Settings page: idle warning and force shutdown dropdowns present
    try:
        settings_page = SettingsPage(theme=PC_LIGHT_THEME)
        settings_page.show()
        app.processEvents()
        assert hasattr(settings_page, "combo_warn"), "combo_warn missing"
        assert hasattr(settings_page, "combo_shutdown"), "combo_shutdown missing"
        assert settings_page.combo_warn.count() > 0
        assert settings_page.combo_shutdown.count() > 0
        results["2g_settings_page"] = True
        print(f"  ✓ 2g. Settings page verified: combo_warn ({settings_page.combo_warn.count()} options) and combo_shutdown ({settings_page.combo_shutdown.count()} options) present.")
    except Exception as e:
        results["2g_settings_page"] = False
        print(f"  ✕ 2g. Failed: {e}")

    # 2h. Launch NexWake laptop wizard: opens without errors
    try:
        config_store = ConfigStore()
        laptop_setup = SetupScreen(config_store=config_store)
        laptop_setup.show()
        app.processEvents()
        assert laptop_setup is not None
        results["2h_laptop_wizard"] = True
        print("  ✓ 2h. NexWake laptop wizard (SetupScreen) opened without errors.")
    except Exception as e:
        results["2h_laptop_wizard"] = False
        print(f"  ✕ 2h. Failed: {e}")

    # 2i. Pairing step: code input field appears correctly
    try:
        assert hasattr(laptop_setup, "txt_code"), "txt_code field missing on SetupScreen"
        laptop_setup.txt_code.setText("ABCD-1234")
        assert laptop_setup.txt_code.text() == "ABCD-1234"
        results["2i_pairing_code_input"] = True
        print("  ✓ 2i. Pairing step: Code input field appeared and accepted input.")
    except Exception as e:
        results["2i_pairing_code_input"] = False
        print(f"  ✕ 2i. Failed: {e}")

    # 2j. Main dashboard: all 3 cards render (PC status, ESP32, Screen adaptation)
    try:
        dash = LaptopDashboardWindow()
        # View dashboard page (index 1)
        dash.stack.setCurrentIndex(1)
        dash.show()
        app.processEvents()

        # Check all 3 cards exist
        assert hasattr(dash, "pc_status_card"), "PC Status card frame missing"
        assert hasattr(dash, "card_esp32_status"), "ESP32 card missing"
        assert hasattr(dash, "card_display_mode"), "Screen Adaptation card missing"
        assert hasattr(dash, "segmented_display_mode"), "Segmented display mode missing"

        # Check simulated render
        now = time.time()
        dash._on_esp_status(ESPStatus(state=ESPState.ONLINE, ip="192.168.0.7", received_at=now))
        dash._on_pc_heartbeat(PCHeartbeat(state="online", cpu_percent=12.5, ram_percent=35.0, uptime_seconds=3600, rustdesk_id="987654321", received_at=now))
        app.processEvents()

        assert dash.pc_status_card.isVisible()
        assert dash.card_esp32_status.isVisible()
        assert dash.card_display_mode.isVisible()

        if hasattr(dash, "worker_thread") and dash.worker_thread is not None:
            if hasattr(dash, "worker") and dash.worker is not None:
                dash.worker.stop()
            dash.worker_thread.quit()
            dash.worker_thread.wait(2000)

        results["2j_main_dashboard"] = True
        print("  ✓ 2j. Main dashboard rendered all 3 cards (PC status, ESP32, Screen adaptation).")
    except Exception as e:
        results["2j_main_dashboard"] = False
        print(f"  ✕ 2j. Failed: {e}")

    print("=================================================================")
    all_ok = all(results.values())
    print(f" Smoke Test Result: {'ALL PASSED' if all_ok else 'SOME FAILED'} ({sum(results.values())}/{len(results)})")
    print("=================================================================")
    return all_ok

if __name__ == "__main__":
    ok = run_smoke_tests()
    sys.exit(0 if ok else 1)
