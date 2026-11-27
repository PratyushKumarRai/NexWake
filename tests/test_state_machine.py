"""
Unit tests for remotepc/core/state_machine.py
Validates every state and transition:
- Fresh heartbeat -> On
- Retained offline -> Off
- Stale heartbeat -> Not responding
- ESP32 offline -> Can't wake: ESP32 offline
- Waking sequence in progress -> Waking up (steps 1, 2, 3)
- Boot detected while waking -> Transition to On
"""

import time
import pytest
from remotepc.core.models import (
    DeviceState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult
)
from remotepc.core.state_machine import evaluate_system_state

def test_state_on():
    now = 1000.0
    hb = PCHeartbeat(state="online", received_at=now - 5)
    esp = ESPStatus(state="online", received_at=now - 10)

    res = evaluate_system_state(hb, esp, current_time=now)
    assert res.state == DeviceState.ON
    assert res.pill_label == "On"
    assert res.pill_style == "success"
    assert res.primary_action_label == "Connect"
    assert res.primary_action_enabled is True

def test_state_off():
    now = 1000.0
    hb = PCHeartbeat(state="offline", received_at=now - 50)
    esp = ESPStatus(state="online", received_at=now - 5)

    res = evaluate_system_state(hb, esp, current_time=now)
    assert res.state == DeviceState.OFF
    assert res.pill_label == "Off"
    assert res.pill_style == "danger"
    assert res.primary_action_label == "Wake and connect"
    assert res.primary_action_enabled is True

def test_state_stale_heartbeat_not_responding():
    now = 1000.0
    # PC reported online, but received_at is 70s ago (exceeding 60s stale threshold)
    hb = PCHeartbeat(state="online", received_at=now - 70)
    esp = ESPStatus(state="online", received_at=now - 5)

    res = evaluate_system_state(hb, esp, current_time=now)
    assert res.state == DeviceState.NOT_RESPONDING
    assert res.pill_label == "Not responding"
    assert res.pill_style == "warning"
    assert res.primary_action_label == "Try wake anyway"
    assert res.primary_action_enabled is True
    assert "missed" in res.hint_text.lower()

def test_state_esp_offline_warns_but_allows_wake():
    now = 1000.0
    hb = PCHeartbeat(state="offline", received_at=now - 60)
    # ESP32 state offline
    esp = ESPStatus(state="offline", received_at=now - 10)

    res = evaluate_system_state(hb, esp, current_time=now)
    assert res.state == DeviceState.OFF
    assert res.pill_label == "Off"
    assert res.primary_action_label == "Try wake anyway"
    assert res.primary_action_enabled is True  # Never block the user
    assert "ESP32" in res.hint_text

def test_state_waking_progress():
    now = 1000.0
    hb = PCHeartbeat(state="offline", received_at=now - 60)
    esp = ESPStatus(state="online", received_at=now - 5)

    res = evaluate_system_state(
        hb, esp,
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=15,
        wake_timeout_seconds=60,
        current_time=now
    )
    assert res.state == DeviceState.WAKING
    assert res.pill_label == "Waking up"
    assert res.pill_style == "warning"
    assert res.primary_action_label == "Cancel"
    assert res.primary_action_enabled is True
    assert res.elapsed_seconds == 15
    assert res.wake_step == WakeStep.WAITING_FOR_BOOT

def test_state_waking_boot_transitions_to_on():
    now = 1000.0
    # PC just sent fresh online heartbeat during waking sequence
    hb = PCHeartbeat(state="online", received_at=now - 1)
    esp = ESPStatus(state="online", received_at=now - 5)

    res = evaluate_system_state(
        hb, esp,
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=22,
        current_time=now
    )
    # Must immediately transition to ON
    assert res.state == DeviceState.ON
    assert res.pill_label == "On"
    assert res.primary_action_label == "Connect"
