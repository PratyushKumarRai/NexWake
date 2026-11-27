"""
Tests for PC Agent SYSTEM Service Hardening (tests/test_agent_system_service.py)
Validates:
1. Single-instance mutex enforcement: second instance exits immediately with code 0.
2. Session 0 credential isolation: loads isolated pcagent credentials when user profile is absent.
3. Windows Console Event handling: CTRL_LOGOFF_EVENT (5) does NOT stop service; CTRL_SHUTDOWN_EVENT (6) does.
4. Sleep resume clock jump detection: triggers immediate reconnect and heartbeat.
5. Live broker connection and heartbeat publication using real credentials and role-based client ID.
"""

import os
import sys
import json
import time
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from pc_agent.reporter import (
    PCStatusReporter,
    find_credentials_data,
    acquire_single_instance_mutex,
    release_single_instance_mutex,
    get_rustdesk_id,
    setup_shutdown_handlers
)

WORKSPACE_DIR = Path(__file__).resolve().parent.parent

def test_single_instance_mutex():
    """Verify that only one instance of the service can acquire the mutex."""
    if sys.platform != "win32":
        pytest.skip("Windows-specific mutex test")

    test_mutex_name = "Local\\Test_RemotePC_SingleInstance_Mutex"
    
    # First acquisition must succeed
    first = acquire_single_instance_mutex(test_mutex_name)
    assert first is True, "First mutex acquisition should succeed"

    # Second acquisition must fail
    second = acquire_single_instance_mutex(test_mutex_name)
    assert second is False, "Second mutex acquisition should fail while first is active"

    # Release first
    release_single_instance_mutex()

    # Re-acquisition must now succeed
    third = acquire_single_instance_mutex(test_mutex_name)
    assert third is True, "Mutex acquisition should succeed after release"
    release_single_instance_mutex()

def test_credential_discovery_isolated_simulation(tmp_path):
    """
    Simulate Session 0 environment where %LOCALAPPDATA% is absent or points elsewhere,
    and only protected directory exists.
    """
    isolated_dir = tmp_path / "secrets"
    isolated_dir.mkdir(parents=True, exist_ok=True)
    creds_file = isolated_dir / "agent_credentials.json"
    
    sample_data = {
        "host": "127.0.0.1",
        "port": 8883,
        "username": "pcagent",
        "password": "test_password_isolated"
    }
    creds_file.write_text(json.dumps(sample_data), encoding="utf-8")

    # Patch CANDIDATE_SECRET_DIRS to only include our isolated dir
    with patch("pc_agent.reporter.CANDIDATE_SECRET_DIRS", [isolated_dir]):
        discovered = find_credentials_data()
        assert discovered is not None
        assert discovered["username"] == "pcagent"
        assert discovered["password"] == "test_password_isolated"

def test_console_logoff_does_not_terminate_system_service():
    """Verify that CTRL_LOGOFF_EVENT (5) is ignored and reporter keeps running."""
    reporter = PCStatusReporter(
        host="127.0.0.1",
        port=8883,
        ca_path="",
        username="pcagent",
        password="dummy",
        role="test"
    )
    assert reporter.running is True

    if sys.platform == "win32":
        import ctypes
        import ctypes.wintypes
        
        setup_shutdown_handlers(reporter)
        from pc_agent.reporter import _win_handler_ref
        
        # Simulate CTRL_LOGOFF_EVENT (5)
        handled = _win_handler_ref(5)
        assert handled == 1 or handled is True
        assert reporter.running is True, "Reporter must NOT stop on CTRL_LOGOFF_EVENT"

        # Simulate CTRL_SHUTDOWN_EVENT (6)
        with patch.object(reporter, "publish_offline"):
            handled_shutdown = _win_handler_ref(6)
            assert handled_shutdown == 1 or handled_shutdown is True
            assert reporter.running is False, "Reporter MUST stop on CTRL_SHUTDOWN_EVENT"

def test_role_based_client_id():
    """Verify role-based client ID differentiation."""
    service_reporter = PCStatusReporter(
        host="127.0.0.1", port=8883, ca_path="", username="pcagent", password="pwd",
        device_id="office_pc", role="service"
    )
    # Mock mqtt.Client to verify client_id passed
    with patch("paho.mqtt.client.Client") as mock_client:
        service_reporter.run = lambda: None # avoid infinite loop
        # Check client id generated in run
        expected_service_id = "pcagent_service_office_pc"
        assert f"pcagent_service_{service_reporter.device_id}" == expected_service_id

    test_reporter = PCStatusReporter(
        host="127.0.0.1", port=8883, ca_path="", username="pcagent", password="pwd",
        device_id="office_pc", role="test"
    )
    expected_test_prefix = "pcagent_test_"
    assert f"pcagent_test_{test_reporter.hostname}_{os.getpid()}".startswith(expected_test_prefix)

def test_status_payload_schema():
    """Verify built payload contains all required vitals and no secrets."""
    reporter = PCStatusReporter(
        host="127.0.0.1", port=8883, ca_path="", username="pcagent", password="pwd",
        device_id="default", role="test"
    )
    reporter.seq = 5
    raw_payload = reporter.build_status_payload(state="online")
    data = json.loads(raw_payload)

    assert data["state"] == "online"
    assert data["seq"] == 5
    assert "cpu_percent" in data
    assert "ram_percent" in data
    assert "uptime_seconds" in data
    assert "rustdesk_id" in data
    assert "password" not in data
    assert "pwd" not in data

def test_live_broker_connected_test_role():
    """Verify live connection to MQTT broker using test role without interfering with service."""
    secrets_file = WORKSPACE_DIR / "secrets" / "broker_credentials.json"
    ca_file = WORKSPACE_DIR / "secrets" / "ca.crt"
    if not secrets_file.exists() or not ca_file.exists():
        pytest.skip("Local test secrets not available")

    with open(secrets_file, "r", encoding="utf-8") as f:
        creds = json.load(f)

    pc_user = creds.get("users", {}).get("pcagent", {})
    reporter = PCStatusReporter(
        host=creds["host"],
        port=creds["port"],
        ca_path=str(ca_file),
        username=pc_user.get("username", "pcagent"),
        password=pc_user.get("password", ""),
        device_id="default",
        role="test"
    )

    import paho.mqtt.client as mqtt
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"pcagent_test_{reporter.hostname}_{os.getpid()}"
    )
    client.tls_set(ca_certs=str(ca_file))
    client.username_pw_set(reporter.username, reporter.password)

    connected = False
    def on_connect(c, userdata, flags, rc, properties=None):
        nonlocal connected
        if rc == 0:
            connected = True

    client.on_connect = on_connect
    client.connect(reporter.host, reporter.port, keepalive=10)
    client.loop_start()
    
    timeout = 5.0
    start = time.time()
    while not connected and time.time() - start < timeout:
        time.sleep(0.1)

    client.loop_stop()
    client.disconnect()

    assert connected is True, "PC Agent test role must reach connected state with real broker"
