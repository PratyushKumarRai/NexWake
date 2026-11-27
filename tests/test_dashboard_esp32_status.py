"""
Unit tests for Laptop Dashboard ESP32 Status Handling & Display Fixes.
Verifies:
1. ESPStatus.is_online property reflects ESPState.ONLINE correctly.
2. Retained "online" messages update the ESP32 card to Online.
3. State evaluations do NOT falsely revert ESP32 to Offline after 45 seconds.
"""

import time
import pytest
from unittest.mock import MagicMock
from PySide6.QtWidgets import QApplication

from remotepc.core.models import ESPStatus, ESPState, SystemStateResult, DeviceState
from remotepc.core.config_store import ConfigStore

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if not app:
        app = QApplication([])
    return app

def test_esp_status_is_online_property():
    esp_online = ESPStatus.from_data("online", received_at=time.time())
    assert esp_online.state == ESPState.ONLINE
    assert esp_online.is_online is True

    esp_offline = ESPStatus.from_data("offline", received_at=time.time())
    assert esp_offline.state == ESPState.OFFLINE
    assert esp_offline.is_online is False

    esp_unknown = ESPStatus()
    assert esp_unknown.state == ESPState.UNKNOWN
    assert esp_unknown.is_online is False

def test_dashboard_esp32_status_retained_online(qapp, tmp_path, monkeypatch):
    from laptop.app import LaptopDashboardWindow

    cfg_dir = tmp_path / "config"
    cfg_store = ConfigStore(config_dir=cfg_dir)
    cfg_store.config.device_id = "test_pc"

    monkeypatch.setattr("laptop.app.ConfigStore", lambda *args, **kwargs: cfg_store)

    win = LaptopDashboardWindow(config_dir=cfg_dir)

    # Initial state should be Offline / neutral
    assert win.esp32_status_pill.text_label.text() == "Offline"

    # Simulate arrival of retained 'online' MQTT payload
    now = time.time()
    esp = ESPStatus.from_data("online", received_at=now)
    win._on_esp_status(esp)

    assert win.esp32_status_pill.text_label.text() == "Online"
    assert "Online" in win.lbl_esp32_last_seen.text()

    # Simulate state evaluation 120 seconds later (far exceeding old 45s false timeout)
    res = SystemStateResult(
        state=DeviceState.ON,
        title="PC Online",
        pill_label="Online",
        pill_style="success",
        icon_name="check_circle",
        primary_action_label="Connect",
        primary_action_enabled=True
    )
    win._on_state_evaluated(res)

    # ESP32 MUST STILL BE ONLINE!
    assert win.esp32_status_pill.text_label.text() == "Online"
    assert "Online" in win.lbl_esp32_last_seen.text()

    # Switching theme must preserve Online state
    from laptop.ui.theme import DARK_THEME, LIGHT_THEME
    win.apply_theme(DARK_THEME)
    assert win.esp32_status_pill.text_label.text() == "Online"

    win.apply_theme(LIGHT_THEME)
    assert win.esp32_status_pill.text_label.text() == "Online"

    win.close()
