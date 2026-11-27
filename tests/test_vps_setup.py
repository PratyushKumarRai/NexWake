"""
Unit tests for pc_app/core/vps_setup.py
Validates output parsing and error handling for remote VPS setup.
"""

from unittest.mock import patch, MagicMock
import pytest
from pc_app.core.vps_setup import parse_mosquitto_setup_output, execute_vps_mosquitto_setup, VpsSetupError

MOCK_SCRIPT_OUTPUT = """
[1/7] Installing prerequisites...
[2/7] Configuring swap...
[3/7] Generating certificates...
[4/7] Creating Mosquitto user accounts...
[5/7] Creating Mosquitto Topic ACLs...
[6/7] Creating Mosquitto configuration...
[7/7] Opening port 8883 in host iptables firewall...

======================================================================
 Mosquitto Setup Complete!
======================================================================
Broker Host (Public IP): 192.0.2.1
Broker Port: 8883 (TLS)
TLS Mode: ca

--- Generated Credentials ---
Role 'esp32'   : username=esp32   password=esp32SecretPass1
Role 'pcagent' : username=pcagent password=pcagentSecretPass2
Role 'laptop'  : username=laptop  password=laptopSecretPass3
-----------------------------
"""

def test_parse_mosquitto_setup_output():
    creds = parse_mosquitto_setup_output(MOCK_SCRIPT_OUTPUT)
    assert creds["host"] == "192.0.2.1"
    assert creds["port"] == 8883
    assert creds["tls_mode"] == "ca"
    assert creds["users"]["esp32"]["username"] == "esp32"
    assert creds["users"]["esp32"]["password"] == "esp32SecretPass1"
    assert creds["users"]["pcagent"]["username"] == "pcagent"
    assert creds["users"]["pcagent"]["password"] == "pcagentSecretPass2"
    assert creds["users"]["laptop"]["username"] == "laptop"
    assert creds["users"]["laptop"]["password"] == "laptopSecretPass3"

def test_vps_setup_validation_errors(tmp_path):
    with pytest.raises(VpsSetupError, match="IP address"):
        execute_vps_mosquitto_setup(host="")

    with patch("pathlib.Path.home", return_value=tmp_path):
        with pytest.raises(VpsSetupError, match="password or private key"):
            execute_vps_mosquitto_setup(host="192.0.2.1", password=None, key_filename=None)
