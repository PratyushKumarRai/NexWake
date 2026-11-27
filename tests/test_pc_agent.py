"""
Unit tests for pc_agent/reporter.py
Validates status metric generation, payload structure, secret exclusion, and LWT handling using mocks.
"""

import json
from unittest.mock import patch, MagicMock
from pc_agent.reporter import PCStatusReporter, find_credentials_data, find_ca_cert_path

def test_status_payload_metrics():
    reporter = PCStatusReporter(
        host="127.0.0.1",
        port=8883,
        ca_path="/path/ca.crt",
        username="pcagent",
        password="secret_password_123",
        device_id="test_pc"
    )
    reporter.rustdesk_id = "123456789"

    raw_json = reporter.build_status_payload(state="online")
    data = json.loads(raw_json)

    assert data["state"] == "online"
    assert "timestamp" in data
    assert "cpu_percent" in data
    assert "ram_percent" in data
    assert "uptime_seconds" in data
    assert data["rustdesk_id"] == "123456789"
    assert "password" not in data
    assert "secret_password_123" not in raw_json

def test_offline_payload():
    reporter = PCStatusReporter(
        host="127.0.0.1",
        port=8883,
        ca_path=None,
        username="pcagent",
        password="pwd",
        device_id="test_pc"
    )

    raw_json = reporter.build_status_payload(state="offline", reason="shutdown")
    data = json.loads(raw_json)

    assert data["state"] == "offline"
    assert data["reason"] == "shutdown"

def test_publish_heartbeat_mqtt():
    reporter = PCStatusReporter(
        host="127.0.0.1",
        port=8883,
        ca_path=None,
        username="pcagent",
        password="pwd",
        device_id="test_pc"
    )
    mock_client = MagicMock()
    mock_res = MagicMock()
    mock_client.publish.return_value = mock_res
    reporter.client = mock_client

    reporter.publish_heartbeat()
    mock_client.publish.assert_called_once()
    args, kwargs = mock_client.publish.call_args
    assert args[0] == "nexwake/test_pc/pc/status"
    assert kwargs.get("retain") is True
    assert kwargs.get("qos") == 1

def test_publish_offline_mqtt():
    reporter = PCStatusReporter(
        host="127.0.0.1",
        port=8883,
        ca_path=None,
        username="pcagent",
        password="pwd",
        device_id="test_pc"
    )
    mock_client = MagicMock()
    mock_res = MagicMock()
    mock_client.publish.return_value = mock_res
    reporter.client = mock_client

    reporter.publish_offline(reason="shutdown")
    mock_client.publish.assert_called_once()
    args, kwargs = mock_client.publish.call_args
    assert args[0] == "nexwake/test_pc/pc/status"
    assert '"state": "offline"' in args[1]
    assert kwargs.get("retain") is True
