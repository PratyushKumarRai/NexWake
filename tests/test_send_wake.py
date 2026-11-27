"""
Unit tests for tools/send_wake.py
Tests credential loading, topic formatting, TLS configuration, and MQTT wake publishing using mocks.
"""

import json
from unittest.mock import patch, MagicMock
from tools.send_wake import find_credentials, find_ca_cert, send_wake_command

def test_find_credentials_custom_path(tmp_path):
    creds_file = tmp_path / "creds.json"
    data = {"host": "1.2.3.4", "port": 8883, "users": {"laptop": {"password": "pwd"}}}
    creds_file.write_text(json.dumps(data), encoding="utf-8")

    result = find_credentials(str(creds_file))
    assert result == data

def test_find_credentials_missing():
    result = find_credentials("/non/existent/path/creds.json")
    assert result is None

def test_find_ca_cert_custom(tmp_path):
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("CERT", encoding="utf-8")
    assert find_ca_cert(str(ca_file)) == str(ca_file.resolve())

def test_send_wake_command_success():
    with patch("paho.mqtt.client.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_pub_res = MagicMock()
        mock_pub_res.is_published.return_value = True
        mock_client.publish.return_value = mock_pub_res

        # Simulate on_connect callback
        def fake_connect(host, port, keepalive):
            if mock_client.on_connect:
                mock_client.on_connect(mock_client, None, {}, 0)
        mock_client.connect.side_effect = fake_connect

        # Simulate ESP32 wake_sent message arriving during sleep
        def fake_sleep(duration):
            if mock_client.on_message:
                msg = MagicMock()
                msg.topic = "nexwake/default/esp/status"
                msg.payload = b"wake_sent"
                mock_client.on_message(mock_client, None, msg)

        with patch("time.sleep", side_effect=fake_sleep):
            res = send_wake_command(
                host="127.0.0.1",
                port=8883,
                ca_path=None,
                username="laptop",
                password="pass",
                device_id="default",
                timeout=2
            )

        assert res is True
        mock_client.publish.assert_called_with("nexwake/default/cmd", "wake", qos=1)
