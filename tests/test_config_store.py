"""
Unit tests for remotepc/core/config_store.py
Validates non-secret config persistence and OS keyring secret storage.
"""

from unittest.mock import patch, MagicMock
from pathlib import Path
from remotepc.core.config_store import ConfigStore

def test_config_store_save_load(tmp_path):
    store = ConfigStore(config_dir=tmp_path)
    store.config.broker_host = "10.0.0.5"
    store.config.broker_port = 8883
    store.config.device_id = "test_pc"
    store.save()

    # Re-instantiate from same directory
    store2 = ConfigStore(config_dir=tmp_path)
    assert store2.config.broker_host == "10.0.0.5"
    assert store2.config.broker_port == 8883
    assert store2.config.device_id == "test_pc"

def test_config_store_keyring_secrets(tmp_path):
    store = ConfigStore(config_dir=tmp_path)

    with patch("keyring.get_password", return_value="broker_secret_123") as mock_get, \
         patch("keyring.set_password") as mock_set:
        store.set_broker_password("new_secret")
        mock_set.assert_called_once_with("NexWake_Broker", "laptop", "new_secret")

        pwd = store.get_broker_password()
        assert pwd == "broker_secret_123"

def test_import_laptop_kit_folder(tmp_path):
    kit_dir = tmp_path / "RemotePC_LaptopKit"
    kit_dir.mkdir()

    creds_file = kit_dir / "laptop_credentials.json"
    creds_file.write_text('{"host": "192.0.2.1", "port": 8883, "tls_mode": "ca", "password": "pass"}', encoding="utf-8")

    ca_file = kit_dir / "ca.crt"
    ca_file.write_text("FAKE CA CERTIFICATE", encoding="utf-8")

    store_dir = tmp_path / "app_data"
    store = ConfigStore(config_dir=store_dir)

    with patch("keyring.set_password") as mock_set:
        ok, msg = store.import_laptop_kit(kit_dir)
        assert ok is True
        assert store.config.broker_host == "192.0.2.1"
        mock_set.assert_called_once_with("NexWake_Broker", "laptop", "pass")
        assert (store_dir / "ca.crt").exists()

        # Delete plaintext test
        deleted = store.delete_plaintext_kit_credentials(kit_dir)
        assert deleted is True
        assert not creds_file.exists()


def test_import_pairing_file(tmp_path):
    from remotepc.core.pairing_file import create_pairing_package

    payload = {
        "server_host": "192.0.2.1",
        "server_port": 8883,
        "tls_mode": "ca",
        "ca_cert": "FAKE CA CRT CONTENT",
        "device_id": "default",
        "laptop_id": "laptop_alpha",
        "broker_username": "laptop_alpha",
        "broker_password": "my_secure_password",
        "rustdesk_id": "123456789",
        "pairing_key": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "pw_version": 2
    }

    code, envelope_str = create_pairing_package(payload)

    pairing_file = tmp_path / "laptop_alpha.remotepc"
    pairing_file.write_text(envelope_str, encoding="utf-8")

    store_dir = tmp_path / "app_data_pairing"
    store = ConfigStore(config_dir=store_dir)

    keyring_mock_storage = {}

    def mock_set_pw(service, user, password):
        keyring_mock_storage[(service, user)] = password

    def mock_get_pw(service, user):
        return keyring_mock_storage.get((service, user))

    with patch("keyring.set_password", side_effect=mock_set_pw), \
         patch("keyring.get_password", side_effect=mock_get_pw):

        ok, msg = store.import_pairing_file(pairing_file, code)
        assert ok is True
        assert "successfully imported" in msg.lower()
        assert store.config.broker_host == "192.0.2.1"
        assert store.config.device_id == "default"
        assert store.config.broker_username == "laptop_alpha"
        assert store.config.last_rustdesk_id == "123456789"
        assert store.config.pw_version == 2
        assert (store_dir / "ca.crt").exists()
        assert (store_dir / "ca.crt").read_text(encoding="utf-8").strip() == "FAKE CA CRT CONTENT"

        # Verify secrets are in keyring
        assert ("NexWake_Broker", "laptop_alpha") in keyring_mock_storage
        assert keyring_mock_storage[("NexWake_Broker", "laptop_alpha")] == "my_secure_password"
        assert ("NexWake_Pairing", "pairing_key") in keyring_mock_storage
        assert ("NexWake_RustDesk", "default") in keyring_mock_storage


def test_mqtt_client_wildcard_resilience():
    from remotepc.core.mqtt_client import MqttCoreClient
    from unittest.mock import MagicMock

    # Test 1: Empty device_id sanitizes to "default"
    client = MqttCoreClient(host="127.0.0.1", device_id="")
    assert client.device_id == "default"
    assert client.pc_status_topic == "nexwake/default/pc/status"
    assert client.esp_status_topic == "nexwake/default/esp/status"
    assert client.cmd_topic == "nexwake/default/cmd"

    # Test 2: Message reception via wildcards / suffix matching
    pc_data_received = None
    esp_data_received = None

    def on_pc(data, now, raw):
        nonlocal pc_data_received
        pc_data_received = data

    def on_esp(state, now):
        nonlocal esp_data_received
        esp_data_received = state

    client.on_pc_status = on_pc
    client.on_esp_status = on_esp

    # Simulate message arrival on nexwake/default/pc/status
    msg_pc = MagicMock()
    msg_pc.topic = "nexwake/default/pc/status"
    msg_pc.payload = b'{"state": "online", "uptime_seconds": 120}'
    msg_pc.retain = True
    client._on_message(None, None, msg_pc)
    assert pc_data_received is not None
    assert pc_data_received.get("state") == "online"

    # Simulate message arrival on nexwake/default/esp/status
    msg_esp = MagicMock()
    msg_esp.topic = "nexwake/default/esp/status"
    msg_esp.payload = b"online"
    msg_esp.retain = True
    client._on_message(None, None, msg_esp)
    assert esp_data_received == "online"


