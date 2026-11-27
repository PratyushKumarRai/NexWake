"""
Unit tests for pc_app/ui/pages/esp32_page.py and server_page.py
Verifies firmware binary path resolution, UI flasher triggers, serial provisioning, and server paths.
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest
from PySide6.QtWidgets import QApplication

from pc_app.ui.pages.esp32_page import ESP32SetupPage, WORKSPACE_DIR as ESP_WORKSPACE_DIR
from pc_app.ui.pages.server_page import ServerConnectionPage, WORKSPACE_DIR as SERVER_WORKSPACE_DIR
from pc_app.ui.theme import DARK_THEME
from pc_app.platforms.windows import WindowsWakeConfigurator


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_esp32_page_workspace_and_firmware_paths(qapp):
    """Verify ESP32 page resolves the correct workspace root and locates firmware.bin."""
    root_dir = Path(__file__).resolve().parent.parent
    assert ESP_WORKSPACE_DIR == root_dir
    assert SERVER_WORKSPACE_DIR == root_dir

    cfg = WindowsWakeConfigurator()
    with patch("pc_app.ui.pages.esp32_page.verify_esp32_online_mqtt", return_value=False), \
         patch("pc_app.ui.pages.esp32_page.probe_esp32_board", return_value={"installed": True, "status": "configured"}):
        page = ESP32SetupPage(configurator=cfg, theme=DARK_THEME)

    assert page.firmware_bin.exists()
    assert page.firmware_bin.name == "firmware.bin"
    assert page.firmware_bin.stat().st_size > 1000000  # 4MB merged firmware


def test_esp32_flash_firmware_success(qapp):
    """Verify _flash_firmware executes correctly in worker thread when a port is selected."""
    cfg = WindowsWakeConfigurator()
    with patch("pc_app.ui.pages.esp32_page.verify_esp32_online_mqtt", return_value=False), \
         patch("pc_app.ui.pages.esp32_page.probe_esp32_board", return_value={"installed": True, "status": "configured"}):
        page = ESP32SetupPage(configurator=cfg, theme=DARK_THEME)

    page.combo_ports.clear()
    page.combo_ports.addItem("COM3 - CP2102", "COM3")

    with patch("pc_app.ui.pages.esp32_page.flash_firmware", return_value=True) as mock_flash, \
         patch("pc_app.ui.pages.esp32_page.QMessageBox.information") as mock_info:
        page._flash_firmware()
        assert page._worker is not None
        page._worker.wait(4000)
        qapp.processEvents()
        mock_flash.assert_called_once()
        args, kwargs = mock_flash.call_args
        assert kwargs["port"] == "COM3"
        assert kwargs["bin_path"] == str(page.firmware_bin)
        assert kwargs["interactive"] is False
        assert "Firmware flashed successfully!" in page.txt_log.toPlainText()


def test_esp32_provision_board_success(qapp, tmp_path):
    """Verify _provision_board sends proper flat JSON configuration over serial."""
    cfg = WindowsWakeConfigurator()
    with patch("pc_app.ui.pages.esp32_page.verify_esp32_online_mqtt", return_value=False), \
         patch("pc_app.ui.pages.esp32_page.probe_esp32_board", return_value={"installed": True, "status": "configured"}):
        page = ESP32SetupPage(configurator=cfg, theme=DARK_THEME)

    # Provide a mock secrets file
    mock_secrets = tmp_path / "broker_credentials.json"
    import json
    mock_secrets.write_text(json.dumps({
        "host": "test.example.com",
        "port": 8883,
        "users": {"esp32": {"password": "testpassword"}}
    }), encoding="utf-8")
    page.secrets_file = mock_secrets

    page.combo_ports.clear()
    page.combo_ports.addItem("COM3 - CP2102", "COM3")
    page.txt_ssid.setText("TestHomeWiFi")
    page.txt_wpass.setText("SuperSecretPass")
    page.txt_mac.setText("AA-BB-CC-DD-EE-FF")

    with patch("pc_app.ui.pages.esp32_page.provision_over_serial", return_value=True) as mock_prov, \
         patch("pc_app.ui.pages.esp32_page.QMessageBox.information") as mock_info, \
         patch.object(page, "check_online_status"), \
         patch.object(page, "probe_board_hardware"):
        page._provision_board()
        assert page._worker is not None
        page._worker.wait(4000)
        qapp.processEvents()
        mock_prov.assert_called_once()
        args, kwargs = mock_prov.call_args
        assert kwargs["port"] == "COM3"
        payload = kwargs["config_payload"]
        assert payload["cmd"] == "provision"
        assert payload["wifi_ssid"] == "TestHomeWiFi"
        assert payload["wifi_pass"] == "SuperSecretPass"
        assert payload["pc_mac"] == "AA-BB-CC-DD-EE-FF"
        assert len(payload["broker_host"]) > 0


def test_probe_board_hardware(qapp):
    """Verify probe_board_hardware updates the firmware status label accurately."""
    cfg = WindowsWakeConfigurator()
    with patch("pc_app.ui.pages.esp32_page.verify_esp32_online_mqtt", return_value=False), \
         patch("pc_app.ui.pages.esp32_page.probe_esp32_board", return_value={
             "installed": True,
             "status": "configured",
             "wifi_connected": True,
             "local_ip": "192.168.0.55",
             "mqtt_connected": True,
             "raw": '{"status":"configured"}'
         }):
        page = ESP32SetupPage(configurator=cfg, theme=DARK_THEME)
        page.combo_ports.clear()
        page.combo_ports.addItem("COM3 - CP2102", "COM3")
        page.probe_board_hardware()
        assert "Installed & Running" in page.lbl_fw_status.text()
        assert "192.168.0.55" in page.lbl_wifi_status.text()


def test_server_connection_page_paths(qapp, tmp_path):
    """Verify ServerConnectionPage loads broker credentials from correct workspace path."""
    mock_secrets = tmp_path / "broker_credentials.json"
    import json
    mock_secrets.write_text(json.dumps({
        "broker_mode": "selfhosted",
        "host": "test.example.com",
        "port": 8883,
        "tls_mode": "ca",
        "users": {"esp32": {"password": "testpassword"}}
    }), encoding="utf-8")
    with patch("pc_app.ui.pages.server_page.WORKSPACE_DIR", tmp_path):
        page = ServerConnectionPage(theme=DARK_THEME)
        page.secrets_file = mock_secrets
        page._load_credentials()
        assert page.secrets_file.exists()
        assert page.txt_host.text() == "test.example.com"
        assert page.spin_port.value() == 8883
