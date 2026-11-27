"""
Unit tests for remotepc/core/wake_controller.py
Validates wake orchestration, timeout handling, and cancellation using fake MQTT source.
"""

import time
from unittest.mock import MagicMock, patch
from remotepc.core.models import WakeStep
from remotepc.core.wake_controller import WakeController

def test_wake_controller_cancel():
    mock_mqtt = MagicMock()
    mock_mqtt.publish_wake.return_value = True

    steps = []
    def on_step(step, elapsed):
        steps.append(step)

    completed = []
    def on_done(ok, msg):
        completed.append((ok, msg))

    ctrl = WakeController(
        mqtt_client=mock_mqtt,
        timeout_seconds=5,
        on_step_change=on_step,
        on_complete=on_done
    )

    ctrl.start_wake_sequence(rustdesk_id="123456789")
    assert ctrl.is_active is True

    # Cancel immediately
    ctrl.cancel()
    assert ctrl.is_active is False
    assert len(completed) == 1
    assert completed[0][0] is False
    assert "cancelled by user" in completed[0][1]

def test_wake_controller_boot_notification():
    mock_mqtt = MagicMock()
    mock_mqtt.publish_wake.return_value = True

    completed = []
    def on_done(ok, msg):
        completed.append((ok, msg))

    ctrl = WakeController(
        mqtt_client=mock_mqtt,
        timeout_seconds=5,
        esp_confirm_timeout=0.02,
        on_complete=on_done
    )

    with patch("remotepc.core.rustdesk_launcher.RustDeskLauncher.launch", return_value=(True, "Session launched")) as mock_launch, \
         patch("time.sleep"):  # Speed up tests
        ctrl.start_wake_sequence(rustdesk_id="123456789")
        time.sleep(0.05)
        # Simulate PC reporting online
        ctrl.notify_pc_online("123456789")

        # Wait briefly for thread to finish
        if ctrl._thread:
            ctrl._thread.join(timeout=1.0)

        assert len(completed) == 1
        assert completed[0][0] is True
        assert completed[0][1] == "Session launched"

def test_wake_controller_differentiated_timeouts():
    """Verify differentiated timeout messages when ESP32 confirmed vs unconfirmed."""
    mock_mqtt = MagicMock()
    mock_mqtt.publish_wake.return_value = True

    # Case A: ESP32 never confirmed wake
    completed_a = []
    ctrl_a = WakeController(mqtt_client=mock_mqtt, timeout_seconds=1, esp_confirm_timeout=0.02, on_complete=lambda ok, msg: completed_a.append((ok, msg)))
    with patch("time.sleep"):
        ctrl_a.start_wake_sequence()
        # Thread times out
        if ctrl_a._thread:
            ctrl_a._thread.join(timeout=2.0)
        assert len(completed_a) == 1
        assert completed_a[0][0] is False
        assert "Wake pulse could not be confirmed" in completed_a[0][1]

    # Case B: ESP32 confirmed wake pulse, but PC never reported
    completed_b = []
    ctrl_b = WakeController(mqtt_client=mock_mqtt, timeout_seconds=1, esp_confirm_timeout=0.02, on_complete=lambda ok, msg: completed_b.append((ok, msg)))
    with patch("time.sleep"):
        ctrl_b.start_wake_sequence()
        # ESP32 confirms
        ctrl_b.notify_esp_event("wake_sent")
        if ctrl_b._thread:
            ctrl_b._thread.join(timeout=2.0)
        assert len(completed_b) == 1
        assert completed_b[0][0] is False
        assert "Wake pulse was sent, but the PC did not report online" in completed_b[0][1]
