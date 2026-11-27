"""
Unit tests for tools/setup_esp32.py
Tests board detection, driver checking, network detection, flashing fallback, and serial provisioning using mocks.
"""

import json
from unittest.mock import patch, MagicMock
from tools.setup_esp32 import (
    detect_connected_boards,
    check_missing_drivers,
    get_local_pc_network_info,
    flash_firmware,
    provision_over_serial,
    verify_esp32_online_mqtt,
)

def test_detect_connected_boards():
    mock_port_cp2102 = MagicMock()
    mock_port_cp2102.device = "COM3"
    mock_port_cp2102.description = "CP2102 USB to UART Bridge"
    mock_port_cp2102.vid = 0x10C4
    mock_port_cp2102.pid = 0xEA60

    mock_port_ch340 = MagicMock()
    mock_port_ch340.device = "COM4"
    mock_port_ch340.description = "USB-SERIAL CH340"
    mock_port_ch340.vid = 0x1A86
    mock_port_ch340.pid = 0x7523

    with patch("serial.tools.list_ports.comports", return_value=[mock_port_cp2102, mock_port_ch340]):
        boards = detect_connected_boards()
        assert len(boards) == 2
        assert boards[0]["port"] == "COM3"
        assert "CP210" in boards[0]["chip_name"]
        assert boards[1]["port"] == "COM4"
        assert "CH340" in boards[1]["chip_name"]

def test_check_missing_drivers():
    mock_res = MagicMock()
    mock_res.stdout = "USB\\VID_1A86&PID_7523\\5&1C4A526&0&1 USB-Serial Problem: 28"
    with patch("subprocess.run", return_value=mock_res):
        recommendations = check_missing_drivers()
        assert len(recommendations) >= 1
        assert "CH340" in recommendations[0]["name"]

def test_get_local_pc_network_info():
    mock_res = MagicMock()
    mock_res.returncode = 0
    mock_res.stdout = json.dumps({
        "Name": "Ethernet",
        "Mac": "AA:BB:CC:DD:EE:FF",
        "IP": "192.168.0.4",
        "Prefix": 24
    })

    with patch("subprocess.run", return_value=mock_res):
        info = get_local_pc_network_info()
        assert info["mac"] == "AA-BB-CC-DD-EE-FF"
        assert info["ip"] == "192.168.0.4"
        assert info["network"] == "192.168.0.0/24"

def test_flash_firmware_success(tmp_path):
    bin_file = tmp_path / "firmware.bin"
    bin_file.write_bytes(b"\x00" * 1024)

    mock_sub = MagicMock()
    mock_sub.returncode = 0
    with patch("subprocess.run", return_value=mock_sub):
        res = flash_firmware("COM3", str(bin_file))
        assert res is True

def test_provision_over_serial_success():
    mock_ser = MagicMock()
    mock_ser.readline.return_value = b'{"status":"ok","message":"saved"}\n'

    with patch("serial.Serial", return_value=mock_ser):
        payload = {"cmd": "provision", "wifi_ssid": "TestSSID"}
        res = provision_over_serial("COM3", payload, timeout=2)
        assert res is True
        mock_ser.write.assert_called()

def test_verify_esp32_online_mqtt():
    with patch("paho.mqtt.client.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        def fake_connect(host, port, keepalive):
            if mock_client.on_connect:
                mock_client.on_connect(mock_client, None, {}, 0)

        mock_client.connect.side_effect = fake_connect

        def fake_sleep(duration):
            if mock_client.on_message:
                msg = MagicMock()
                msg.topic = "nexwake/default/esp/status"
                msg.payload = b"online"
                mock_client.on_message(mock_client, None, msg)

        with patch("time.sleep", side_effect=fake_sleep):
            res = verify_esp32_online_mqtt(
                host="127.0.0.1",
                port=8883,
                ca_path=None,
                username="laptop",
                password="pass",
                device_id="default",
                timeout=2
            )
            assert res is True
