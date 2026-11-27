"""
Unit tests for tools/view_status.py
Validates status evaluation rules: On, Off, and Not responding (heartbeat timeout).
"""

import time
from tools.view_status import evaluate_pc_state, format_uptime, HEARTBEAT_TIMEOUT

def test_evaluate_pc_state_online():
    now = time.time()
    pc_data = {
        "state": "online",
        "timestamp": int(now - 5),
        "cpu_percent": 15.0,
        "ram_percent": 40.0
    }
    state, desc = evaluate_pc_state(pc_data, now)
    assert state == "On"
    assert "Active" in desc

def test_evaluate_pc_state_offline():
    now = time.time()
    pc_data = {
        "state": "offline",
        "reason": "shutdown",
        "timestamp": int(now - 10)
    }
    state, desc = evaluate_pc_state(pc_data, now)
    assert state == "Off"
    assert "offline" in desc

def test_evaluate_pc_state_not_responding():
    now = time.time()
    # Heartbeat is older than HEARTBEAT_TIMEOUT
    pc_data = {
        "state": "online",
        "timestamp": int(now - (HEARTBEAT_TIMEOUT + 15)),
        "cpu_percent": 15.0
    }
    state, desc = evaluate_pc_state(pc_data, now)
    assert state == "Not responding"
    assert "Missed heartbeat" in desc

def test_evaluate_pc_state_none():
    state, desc = evaluate_pc_state(None, time.time())
    assert state == "Unknown"

def test_format_uptime():
    assert format_uptime(45) == "45s"
    assert format_uptime(125) == "2m 5s"
    assert format_uptime(3665) == "1h 1m 5s"
    assert format_uptime(90061) == "1d 1h 1m 1s"
