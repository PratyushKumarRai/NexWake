"""
Unit tests for live broker payload contracts and state machine robustness (tests/test_contract.py).
Tests using actual captured live broker payloads as fixtures.
"""

import time
import json
import pytest

from remotepc.core.models import (
    DeviceState, ESPState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult
)
from remotepc.core.state_machine import evaluate_system_state
from remotepc.core.wake_controller import WakeController

# Broker test fixtures
LIVE_PC_OFFLINE_PAYLOAD = {
    "state": "offline",
    "timestamp": 1794631886,
    "hostname": "HostPC",
    "uptime_seconds": 15,
    "cpu_percent": 50.9,
    "ram_percent": 13.9,
    "rustdesk_id": "123456789",
    "reason": "unclean_disconnect"
}

LIVE_PC_ONLINE_PAYLOAD = {
    "state": "online",
    "timestamp": 1794638782,
    "hostname": "HostPC",
    "uptime_seconds": 3600,
    "cpu_percent": 12.4,
    "ram_percent": 34.2,
    "rustdesk_id": "123456789"
}

# Real payload captured from owner's setup during boot investigation (uptime 932s)
REAL_PAYLOAD_BOOT_UPTIME_932 = {
    "state": "online",
    "timestamp": 1731742000,
    "hostname": "HostPC",
    "uptime_seconds": 932,
    "cpu_percent": 3.6,
    "ram_percent": 34.1,
    "rustdesk_id": "123456789"
}

def test_contract_pc_heartbeat_field_mapping():
    """Verify PCHeartbeat accurately maps field names from live pc_agent payloads."""
    now = time.time()
    hb = PCHeartbeat.from_dict(LIVE_PC_ONLINE_PAYLOAD, received_at=now)

    assert hb.state == "online"
    assert hb.cpu_percent == 12.4
    assert hb.ram_percent == 34.2
    assert hb.uptime_seconds == 3600
    assert hb.rustdesk_id == "123456789"
    assert hb.hostname == "HostPC"
    assert hb.received_at == now

def test_contract_pc_heartbeat_offline_payload():
    """Verify offline payload mapping with reason."""
    now = time.time()
    hb = PCHeartbeat.from_dict(LIVE_PC_OFFLINE_PAYLOAD, received_at=now)

    assert hb.state == "offline"
    assert hb.reason == "unclean_disconnect"
    assert hb.rustdesk_id == "123456789"

def test_contract_esp_status_state_transitions():
    """
    Verify ESP32 status parsing:
    1. 'online' sets state to ONLINE.
    2. 'wake_sent' does NOT change online state.
    3. 'offline' sets state to OFFLINE.
    """
    now = time.time()
    # 1. Online
    esp1 = ESPStatus.from_data("online", received_at=now)
    assert esp1.state == ESPState.ONLINE

    # 2. Wake sent
    esp2 = ESPStatus.from_data("wake_sent", received_at=now + 1, previous_status=esp1)
    assert esp2.state == ESPState.ONLINE
    assert esp2.last_event == "wake_sent"

    # 3. Offline
    esp3 = ESPStatus.from_data("offline", received_at=now + 2, previous_status=esp2)
    assert esp3.state == ESPState.OFFLINE

def test_state_machine_pc_on_unaffected_by_esp():
    """When PC is freshly ON, state MUST be ON and Connect enabled, even if ESP is offline."""
    now = 1000.0
    hb = PCHeartbeat.from_dict(LIVE_PC_ONLINE_PAYLOAD, received_at=now)
    esp_offline = ESPStatus(state=ESPState.OFFLINE, received_at=now)

    res = evaluate_system_state(
        pc_heartbeat=hb,
        esp_status=esp_offline,
        current_time=now + 2.0
    )

    assert res.state == DeviceState.ON
    assert res.pill_label == "On"
    assert res.primary_action_label == "Connect"
    assert res.primary_action_enabled is True

def test_state_machine_esp_offline_never_blocks_user():
    """When PC is OFF and ESP32 is OFFLINE, primary button MUST be 'Try wake anyway' and ENABLED."""
    now = 1000.0
    hb = PCHeartbeat.from_dict(LIVE_PC_OFFLINE_PAYLOAD, received_at=now)
    esp_offline = ESPStatus(state=ESPState.OFFLINE, received_at=now)

    res = evaluate_system_state(
        pc_heartbeat=hb,
        esp_status=esp_offline,
        current_time=now + 5.0
    )

    assert res.state == DeviceState.OFF
    assert res.pill_label == "Off"
    assert res.primary_action_label == "Try wake anyway"
    assert res.primary_action_enabled is True  # User is never blocked!
    assert "ESP32" in res.hint_text

def test_contract_real_boot_payload_uptime_932():
    """Verify contract parsing with the real live payload captured during boot investigation."""
    now = 1000.0
    hb = PCHeartbeat.from_dict(REAL_PAYLOAD_BOOT_UPTIME_932, received_at=now)
    assert hb.state == "online"
    assert hb.uptime_seconds == 932
    assert hb.cpu_percent == 3.6
    assert hb.ram_percent == 34.1
    assert hb.rustdesk_id == "123456789"
    assert hb.hostname == "HostPC"

    # Evaluated state within 10 seconds of arrival must be ON (green)
    res = evaluate_system_state(
        pc_heartbeat=hb,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=now),
        current_time=now + 10.0
    )
    assert res.state == DeviceState.ON
    assert res.pill_label == "On"
    assert res.pill_style == "success"

def test_state_machine_absent_heartbeat_is_unknown():
    """When no heartbeat has ever been received, state must be UNKNOWN with plain explanation."""
    now = 1000.0
    res = evaluate_system_state(
        pc_heartbeat=None,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=now),
        current_time=now
    )
    assert res.state == DeviceState.UNKNOWN
    assert res.pill_label == "Unknown"
    assert res.pill_style == "neutral"
    assert "PC: No status received yet" in res.explanation
    assert res.primary_action_label == "Wake and connect"

def test_state_machine_heartbeat_age_thresholds():
    """
    Arrival-time based age thresholds:
    - age <= 30s: ON (green)
    - 30s < age <= 60s: ON (Delayed) (yellow)
    - age > 60s: NOT_RESPONDING (orange/amber)
    """
    now = 1000.0
    hb = PCHeartbeat.from_dict(REAL_PAYLOAD_BOOT_UPTIME_932, received_at=now)

    # 1. Fresh (age = 15s)
    res1 = evaluate_system_state(pc_heartbeat=hb, esp_status=None, current_time=now + 15.0)
    assert res1.pill_style == "success"
    assert res1.pill_label == "On"

    # 2. Delayed (age = 45s)
    res2 = evaluate_system_state(pc_heartbeat=hb, esp_status=None, current_time=now + 45.0)
    assert res2.pill_style == "warning"
    assert "Delayed" in res2.pill_label

    # 3. Stale (age = 75s)
    res3 = evaluate_system_state(pc_heartbeat=hb, esp_status=None, current_time=now + 75.0)
    assert res3.state == DeviceState.NOT_RESPONDING
    assert res3.pill_label == "Not responding"
    assert res3.pill_style == "warning"
    assert res3.primary_action_label == "Try wake anyway"

def test_waking_elapsed_over_60s_flags_connect_anyway():
    """When waking for >= 60s, show_connect_anyway_banner must be True."""
    wake_sent_time = 1000.0
    res_under = evaluate_system_state(
        pc_heartbeat=None,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=wake_sent_time),
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=30,
        current_time=wake_sent_time + 30.0,
        wake_sent_at=wake_sent_time
    )
    assert res_under.show_connect_anyway_banner is False

    res_over = evaluate_system_state(
        pc_heartbeat=None,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=wake_sent_time),
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=65,
        current_time=wake_sent_time + 65.0,
        wake_sent_at=wake_sent_time
    )
    assert res_over.show_connect_anyway_banner is True

def test_state_machine_esp_unknown_allows_wake():
    """When ESP32 status is UNKNOWN (e.g. at startup), dashboard MUST allow 'Wake and connect'."""
    now = 1000.0
    hb = PCHeartbeat.from_dict(LIVE_PC_OFFLINE_PAYLOAD, received_at=now)
    esp_unknown = ESPStatus(state=ESPState.UNKNOWN, received_at=now)

    res = evaluate_system_state(
        pc_heartbeat=hb,
        esp_status=esp_unknown,
        current_time=now + 5.0
    )

    assert res.state == DeviceState.OFF
    assert res.pill_label == "Off"
    assert res.primary_action_label == "Wake and connect"
    assert res.primary_action_enabled is True

def test_wake_sequence_discards_pre_wake_heartbeats():
    """Old retained heartbeats received before wake_sent_at MUST NOT count as wake completion."""
    wake_sent_time = 1000.0
    old_heartbeat_time = 995.0  # 5 seconds before wake was sent

    old_hb = PCHeartbeat.from_dict(LIVE_PC_ONLINE_PAYLOAD, received_at=old_heartbeat_time)

    # State machine should still report WAKING, not ON
    res = evaluate_system_state(
        pc_heartbeat=old_hb,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=old_heartbeat_time),
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=10,
        current_time=wake_sent_time + 10.0,
        wake_sent_at=wake_sent_time
    )

    assert res.state == DeviceState.WAKING
    assert res.pill_label == "Waking up"

    # Now simulate a fresh heartbeat arriving AFTER wake was sent
    new_heartbeat_time = wake_sent_time + 15.0
    new_hb = PCHeartbeat.from_dict(LIVE_PC_ONLINE_PAYLOAD, received_at=new_heartbeat_time)

    res2 = evaluate_system_state(
        pc_heartbeat=new_hb,
        esp_status=ESPStatus(state=ESPState.ONLINE, received_at=old_heartbeat_time),
        is_waking=True,
        wake_step=WakeStep.WAITING_FOR_BOOT,
        elapsed_wake_seconds=15,
        current_time=wake_sent_time + 15.0,
        wake_sent_at=wake_sent_time
    )

    assert res2.state == DeviceState.ON
    assert res2.pill_label == "On"
    assert res2.primary_action_label == "Connect"


def test_contract_heartbeat_with_and_without_pw_version():
    """Verify PCHeartbeat correctly parses both modern payloads with pw_version and legacy payloads without it."""
    payload_with_v = {
        "state": "online",
        "timestamp": 1794820000,
        "seq": 105,
        "hostname": "HostPC",
        "uptime_seconds": 932,
        "cpu_percent": 3.6,
        "ram_percent": 34.1,
        "rustdesk_id": "123456789",
        "pw_version": 2
    }
    hb_v = PCHeartbeat.from_dict(payload_with_v, received_at=time.time())
    assert hb_v.pw_version == 2
    assert hb_v.rustdesk_id == "123456789"

    payload_legacy = {
        "state": "online",
        "timestamp": 1794820000,
        "seq": 105,
        "hostname": "HostPC",
        "uptime_seconds": 932,
        "cpu_percent": 3.6,
        "ram_percent": 34.1,
        "rustdesk_id": "123456789"
    }
    hb_leg = PCHeartbeat.from_dict(payload_legacy, received_at=time.time())
    assert hb_leg.pw_version is None
    assert hb_leg.rustdesk_id == "123456789"
