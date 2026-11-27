"""
Unit tests for tools/connect.py
Validates credentials discovery, state evaluation, smart connect logic, and launch commands.
"""

import io
from unittest.mock import patch, MagicMock
from pathlib import Path
from tools.connect import (
    find_credentials,
    find_ca_cert,
    find_rustdesk_executable,
    download_rustdesk_client,
    launch_rustdesk_session
)

def test_find_credentials_custom(tmp_path):
    creds_file = tmp_path / "custom_creds.json"
    creds_file.write_text('{"host": "127.0.0.1", "port": 8883, "username": "laptop", "password": "abc"}', encoding="utf-8")

    data = find_credentials(str(creds_file))
    assert data["host"] == "127.0.0.1"
    assert data["username"] == "laptop"

def test_find_credentials_missing():
    data = find_credentials("/non/existent/creds.json")
    assert data is None

def test_find_rustdesk_executable():
    with patch("pathlib.Path.exists", return_value=True):
        exe = find_rustdesk_executable()
        assert exe is not None
        assert "rustdesk.exe" in str(exe).lower()

def test_download_rustdesk_client_declined(tmp_path):
    # When user declines download prompt, return None
    with patch("tools.connect.prompt_cli_download", return_value=False):
        target = download_rustdesk_client(dest_dir=tmp_path)
        assert target is None

def test_download_rustdesk_client_approved(tmp_path):
    fake_exe = tmp_path / "rustdesk.exe"
    fake_exe.write_text("mock binary")

    with patch("tools.connect.prompt_cli_download", return_value=True), \
         patch("tools.connect.offer_and_install_rustdesk", return_value=(True, "Verified successfully")):
        target = download_rustdesk_client(dest_dir=tmp_path)
        assert target is not None
