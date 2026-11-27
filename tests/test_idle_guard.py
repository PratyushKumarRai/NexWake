"""
Tests for Two-Tier PC Auto-Shutdown & Idle Guard System (tests/test_idle_guard.py)
Verifies:
- Config reading and saving for Tier 1 (idle_warn_minutes) and Tier 2 (idle_shutdown_hours).
- Tier 1 warning trigger at configured minutes (no shutdown during Tier 1).
- 'keep_alive' snoozes Tier 1 warning by 30 mins without extending Tier 2 hard limit.
- Tier 2 hard shutdown trigger after 6 hours total idle time.
- Remote session activity resets both timers to zero.
- Local user activity resets both timers to zero.
- idle_shutdown_hours = 0 disables hard shutdown.
- idle_warn_minutes = 0 skips warning and goes straight to hard shutdown.
- Reporter integration: publishing 'idle_warning' and 'shutting_down' heartbeats, and handling 'keep_alive'.
- Laptop dashboard worker send_keep_alive() and UI banner display.
"""

import time
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from pc_agent.idle_guard import (
    IdleGuard,
    get_idle_warn_minutes,
    get_idle_shutdown_hours,
    set_idle_settings,
    check_local_user_active,
    check_remote_session_active
)

def test_config_reading_and_writing(tmp_path, monkeypatch):
    test_cfg = tmp_path / "config.json"
    test_local = tmp_path / "local_pc_config.json"
    monkeypatch.setattr("pc_agent.idle_guard.CONFIG_PATHS", [test_cfg, test_local])
    monkeypatch.setattr("pc_agent.idle_guard.Path", lambda *args: test_cfg if "config.json" in str(args) else Path(*args))

    # Defaults
    assert get_idle_warn_minutes() == 30
    assert get_idle_shutdown_hours() == 6

    # Update settings
    with open(test_cfg, "w", encoding="utf-8") as f:
        json.dump({"idle_warn_minutes": 15, "idle_shutdown_hours": 4}, f)

    assert get_idle_warn_minutes() == 15
    assert get_idle_shutdown_hours() == 4

    # 0 = disabled
    with open(test_cfg, "w", encoding="utf-8") as f:
        json.dump({"idle_warn_minutes": 0, "idle_shutdown_hours": 0}, f)

    assert get_idle_warn_minutes() == 0
    assert get_idle_shutdown_hours() == 0

def test_tier_1_warning_triggers_without_shutdown():
    shutdown_mock = MagicMock()
    shutdown_cb = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,      # 30 min warning
        shutdown_config_reader=lambda: 6,   # 6 hour shutdown
        remote_checker=lambda: False,
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_shutdown_callback=shutdown_cb,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # At 29 minutes -> no warning, no shutdown
    assert guard.tick(now=start + (29 * 60)) is False
    warn_cb.assert_not_called()
    shutdown_mock.assert_not_called()

    # At 30 minutes -> TIER 1 WARNING FIRES
    assert guard.tick(now=start + (30 * 60)) is False
    warn_cb.assert_called_once()
    assert "No activity for 30 minutes. PC will shut down in 5.5 hours if still idle." in warn_cb.call_args[0][0]

    # Crucial: No shutdown during Tier 1
    shutdown_mock.assert_not_called()
    shutdown_cb.assert_not_called()

    # Subsequent tick does not re-emit warning while active
    assert guard.tick(now=start + (31 * 60)) is False
    assert warn_cb.call_count == 1

def test_keep_alive_snoozes_warning_by_30m_without_extending_hard_limit():
    shutdown_mock = MagicMock()
    shutdown_cb = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,
        shutdown_config_reader=lambda: 6,
        remote_checker=lambda: False,
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_shutdown_callback=shutdown_cb,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # Trigger initial warning at 30 minutes (t = start + 1800)
    guard.tick(now=start + 1800.0)
    assert guard.is_warning_active is True
    assert warn_cb.call_count == 1

    # User clicks 'Keep On' at t = start + 1850 -> keep_alive received
    guard.keep_alive(now=start + 1850.0)
    assert guard.is_warning_active is False
    # Snoozed until t = 1850 + 1800 = start + 3650
    assert guard.warn_snooze_until == (start + 1850.0 + 1800.0)
    # Total idle start time must remain unchanged!
    assert guard.idle_start_time == start

    # Check at t = start + 3000 (50 mins total idle, 19 mins after keep_alive):
    # Warning must NOT fire during snooze
    assert guard.tick(now=start + 3000.0) is False
    assert warn_cb.call_count == 1
    shutdown_mock.assert_not_called()

    # Check at t = start + 3650 (30 mins after keep_alive):
    # Warning fires again
    assert guard.tick(now=start + 3650.0) is False
    assert warn_cb.call_count == 2
    assert "No activity for 30 minutes" in warn_cb.call_args[0][0]

    # Hard shutdown limit still scheduled at exactly start + 6 hours (21600s)!
    # At t = start + 21599s -> no shutdown
    assert guard.tick(now=start + 21599.0) is False
    shutdown_mock.assert_not_called()

    # At t = start + 21600s (6 hours total idle) -> TIER 2 HARD SHUTDOWN
    assert guard.tick(now=start + 21600.0) is True
    shutdown_cb.assert_called_once_with("No activity for 6 hours.")
    shutdown_mock.assert_called_once_with(
        ["shutdown", "/s", "/t", "60", "/c", "RemotePC: idle for 6 hours"]
    )

def test_tier_2_hard_shutdown_triggers_at_6_hours():
    shutdown_mock = MagicMock()
    shutdown_cb = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,
        shutdown_config_reader=lambda: 6,
        remote_checker=lambda: False,
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_shutdown_callback=shutdown_cb,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # At 6 hours (21,600s) -> SHUTDOWN
    assert guard.tick(now=start + 21600.0) is True
    shutdown_cb.assert_called_once_with("No activity for 6 hours.")
    shutdown_mock.assert_called_once_with(
        ["shutdown", "/s", "/t", "60", "/c", "RemotePC: idle for 6 hours"]
    )

def test_remote_activity_resets_both_timers():
    shutdown_mock = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,
        shutdown_config_reader=lambda: 6,
        remote_checker=MagicMock(side_effect=[False, True, False]),
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # Idle for 2000s -> warning fires
    guard.tick(now=start + 2000.0)
    assert guard.is_warning_active is True

    # Remote session connects at t = start + 3000
    guard.tick(now=start + 3000.0)
    assert guard.is_warning_active is False
    assert guard.idle_start_time == start + 3000.0
    assert guard.warn_snooze_until == 0.0

    # Remote session ends at t = start + 4000
    guard.tick(now=start + 4000.0)
    assert guard.idle_start_time == start + 4000.0
    assert guard.warn_snooze_until == 0.0

def test_local_activity_resets_both_timers():
    shutdown_mock = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,
        shutdown_config_reader=lambda: 6,
        remote_checker=lambda: False,
        local_checker=MagicMock(side_effect=[True, False]),
        shutdown_executor=shutdown_mock,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start - 20000.0  # Would be 5.5 hours idle
    guard.is_warning_active = True

    # User active at console at t = start
    assert guard.tick(now=start) is False
    assert guard.is_warning_active is False
    assert guard.idle_start_time == start
    assert guard.warn_snooze_until == 0.0

def test_shutdown_hours_zero_disables_hard_shutdown():
    shutdown_mock = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 30,
        shutdown_config_reader=lambda: 0,  # Disabled
        remote_checker=lambda: False,
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # Warning still fires at 30 mins
    assert guard.tick(now=start + 1800.0) is False
    assert warn_cb.call_count == 1
    assert "No activity for 30 minutes." in warn_cb.call_args[0][0]

    # After 12 hours (43,200s), NO shutdown
    assert guard.tick(now=start + 43200.0) is False
    shutdown_mock.assert_not_called()

def test_warn_minutes_zero_skips_warning_and_shuts_down_at_hard_limit():
    shutdown_mock = MagicMock()
    shutdown_cb = MagicMock()
    warn_cb = MagicMock()

    guard = IdleGuard(
        warn_config_reader=lambda: 0,      # Warning disabled
        shutdown_config_reader=lambda: 6,  # 6h shutdown
        remote_checker=lambda: False,
        local_checker=lambda: False,
        shutdown_executor=shutdown_mock,
        on_shutdown_callback=shutdown_cb,
        on_warning_callback=warn_cb
    )

    start = 100000.0
    guard.idle_start_time = start

    # Check at 30 mins, 1 hour, 5 hours -> zero warnings
    assert guard.tick(now=start + 1800.0) is False
    assert guard.tick(now=start + 3600.0) is False
    assert guard.tick(now=start + 18000.0) is False
    warn_cb.assert_not_called()

    # At 6 hours -> straight to shutdown
    assert guard.tick(now=start + 21600.0) is True
    warn_cb.assert_not_called()
    shutdown_mock.assert_called_once_with(
        ["shutdown", "/s", "/t", "60", "/c", "RemotePC: idle for 6 hours"]
    )

def test_reporter_handles_keep_alive_command():
    from pc_agent.reporter import PCStatusReporter

    reporter = PCStatusReporter(
        host="localhost",
        port=8883,
        ca_path="",
        username="user",
        password="pwd",
        device_id="test_dev"
    )
    reporter.client = MagicMock()
    reporter.idle_guard = MagicMock()

    msg = MagicMock()
    msg.payload = b"keep_alive"

    reporter.on_message(reporter.client, None, msg)

    # Must call keep_alive on IdleGuard
    reporter.idle_guard.keep_alive.assert_called_once()

    # Must publish an online heartbeat to clear warning on dashboard
    reporter.client.publish.assert_called()
    call_args = reporter.client.publish.call_args_list[-1]
    topic = call_args[0][0]
    payload = json.loads(call_args[0][1])
    assert topic == "nexwake/test_dev/pc/status"
    assert payload["state"] == "online"

def test_reporter_tier_1_and_tier_2_callbacks():
    from pc_agent.reporter import PCStatusReporter

    reporter = PCStatusReporter(
        host="localhost",
        port=8883,
        ca_path="",
        username="user",
        password="pwd",
        device_id="test_dev"
    )
    reporter.client = MagicMock()

    # Tier 1 Warning Callback
    reporter._on_idle_warning("No activity for 30 minutes.")
    call_args = reporter.client.publish.call_args_list[-1]
    payload = json.loads(call_args[0][1])
    assert payload["state"] == "idle_warning"
    assert payload["reason"] == "No activity for 30 minutes."

    # Tier 2 Shutdown Callback
    reporter._on_idle_shutdown("No activity for 6 hours.")
    call_args = reporter.client.publish.call_args_list[-1]
    payload = json.loads(call_args[0][1])
    assert payload["state"] == "shutting_down"
    assert payload["reason"] == "No activity for 6 hours."

def test_laptop_worker_send_keep_alive():
    from laptop.worker import DashboardWorker

    config_store = MagicMock()
    worker = DashboardWorker(config_store)
    worker._mqtt_client = MagicMock()

    worker.send_keep_alive()
    worker._mqtt_client.publish_command.assert_called_once_with("keep_alive")

def test_laptop_dashboard_banner_visibility():
    import os
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    from laptop.app import LaptopDashboardWindow
    from remotepc.core.models import PCHeartbeat

    config_store = MagicMock()
    config_store.is_configured.return_value = True
    config_store.config.theme_mode = "light"
    config_store.config.pc_display_name = "Desktop PC"
    config_store.config.last_rustdesk_id = "123456789"
    config_store.config.pw_version = 1
    config_store.config.display_mode = "match"

    with patch("laptop.app.ConfigStore", return_value=config_store), \
         patch.object(LaptopDashboardWindow, "_start_worker"):
        win = LaptopDashboardWindow()
        win.show()

        # 1. Heartbeat with state = "idle_warning" -> Banner becomes visible
        hb_warn = PCHeartbeat(state="idle_warning", reason="No activity for 30 minutes.")
        win._on_pc_heartbeat(hb_warn)
        assert win.banner_idle_warning.isVisible() is True
        assert "No activity for 30 minutes" in win.lbl_idle_warn_text.text()

        # 2. User clicks 'Keep On' -> sends keep_alive, hides banner
        win.worker = MagicMock()
        win.btn_keep_on.click()
        win.worker.send_keep_alive.assert_called_once()
        assert win.banner_idle_warning.isVisible() is False

        # 3. Heartbeat returns to state = "online" -> Banner remains hidden
        hb_online = PCHeartbeat(state="online")
        win._on_pc_heartbeat(hb_online)
        assert win.banner_idle_warning.isVisible() is False

        # 4. Heartbeat state = "shutting_down" -> Banner remains hidden
        hb_shutdown = PCHeartbeat(state="shutting_down", reason="No activity for 6 hours.")
        win._on_pc_heartbeat(hb_shutdown)
        assert win.banner_idle_warning.isVisible() is False
        win.close()
