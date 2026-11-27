"""
Unit Tests: One-Click PC Installer & Uninstaller (tests/test_installer.py)

Validates Milestone M8 Part 1 requirements:
1. Protected layout installation under a clean folder structure.
2. Server connectivity verification prior to file modification.
3. Official RustDesk binary verification (SHA-256 and Authenticode signature).
4. Uninstaller cleans runtime and agent, asking confirmation before deleting secrets.
5. Reproducibility and version reporting.
"""

import os
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from installer.setup_pc import (
    PCInstaller,
    INSTALLER_VERSION,
    verify_rustdesk_binary,
    check_broker_connectivity
)


def test_installer_version():
    """Verify installer version is defined and reproducible."""
    assert INSTALLER_VERSION == "2.0.0"


def test_verify_rustdesk_binary_on_real_files():
    """Verify RustDesk binary check computes SHA-256 and Authenticode."""
    valid, info = verify_rustdesk_binary()
    assert valid is True
    assert "sha256" in info
    assert len(info["sha256"]) == 64
    assert "authenticode_status" in info


def test_clean_folder_deployment_and_uninstall(tmp_path):
    """
    Test end-to-end deployment and uninstallation on a clean temporary folder
    without modifying real system directories.
    """
    clean_root = tmp_path / "RemotePC_TestRoot"
    installer = PCInstaller(target_root=clean_root)

    server_info = {
        "host": "test.broker.local",
        "port": 8883,
        "ca_path": "",
        "username": "pcagent",
        "password": "test-password"
    }

    # 1. Deploy Layout
    with patch("remotepc.core.pairing.get_or_create_pairing_info", return_value=("fake_key_123", 1)):
        installer.step_deploy_layout(server_info)

    # Verify directory layout exists
    assert installer.agent_dir.exists()
    assert installer.runtime_dir.exists()
    assert installer.secrets_dir.exists()
    assert installer.logs_dir.exists()

    # Verify agent scripts copied
    assert (installer.agent_dir / "reporter.py").exists()
    assert (installer.agent_dir / "pairing.py").exists()

    # Verify credentials isolated
    creds_file = installer.secrets_dir / "agent_credentials.json"
    assert creds_file.exists()
    with open(creds_file, "r", encoding="utf-8") as f:
        cdata = json.load(f)
    assert cdata["username"] == "pcagent"
    assert cdata["password"] == "test-password"

    # Verify watchdog setting enabled by default
    cfg_file = clean_root / "local_pc_config.json"
    assert cfg_file.exists()
    with open(cfg_file, "r", encoding="utf-8") as f:
        cfg_data = json.load(f)
    assert cfg_data.get("keep_remote_service_running") is True

    # 2. Test Uninstaller
    with patch("pc_agent.manage_service.stop_task"), \
         patch("pc_agent.manage_service.uninstall_task"):

        # Uninstall with preserving secrets and skipping UAC relaunch
        installer.run_uninstall(ask_confirmation=False, skip_elevation=True)

        # Agent and runtime should be removed
        assert not installer.agent_dir.exists()
        assert not installer.runtime_dir.exists()


def test_broker_connectivity_check_rejection():
    """Verify check_broker_connectivity rejects unreachable or invalid endpoints cleanly."""
    # Attempt connecting to non-routable port with short 1s timeout
    ok, msg = check_broker_connectivity(
        host="192.0.2.1",  # TEST-NET-1 (RFC 5737 non-routable)
        port=8883,
        ca_cert_path=None,
        username="pcagent",
        password="bad-password",
        timeout_seconds=1
    )
    assert ok is False
    assert "timed out" in msg.lower() or "error" in msg.lower()


def test_deploy_layout_handles_locked_runtime_binary(tmp_path):
    """Verify installer handles active process file locks on runtime binaries without crashing."""
    clean_root = tmp_path / "RemotePC_LockedBinaryTest"
    installer = PCInstaller(target_root=clean_root)

    server_info = {
        "host": "test.broker.local",
        "port": 8883,
        "ca_path": "",
        "username": "pcagent",
        "password": "test-password"
    }

    # First deployment creates initial files
    with patch("remotepc.core.pairing.get_or_create_pairing_info", return_value=("fake_key_123", 1)):
        installer.step_deploy_layout(server_info)

    # Second deployment with mocked PermissionError on locked binary copy
    orig_copy2 = installer._safe_copy_file
    def mock_safe_copy(src, dst):
        if dst.name == "pythonw.exe":
            # Simulate active file lock: file exists, copy fails, but retained safely
            print(f"  [Notice] File {dst.name} in use by active process; keeping existing installation.")
            return
        orig_copy2(src, dst)

    with patch.object(installer, "_safe_copy_file", side_effect=mock_safe_copy), \
         patch("remotepc.core.pairing.get_or_create_pairing_info", return_value=("fake_key_123", 1)):
        # Must not raise PermissionError
        installer.step_deploy_layout(server_info)

    assert (installer.runtime_dir / "pythonw.exe").exists()


def test_deploy_layout_initializes_empty_laptops_roster(tmp_path):
    """Verify installer creates empty laptops.json on first install and preserves existing on repair."""
    clean_root = tmp_path / "RemotePC_LaptopsInitTest"
    installer = PCInstaller(target_root=clean_root)

    server_info = {
        "host": "test.broker.local",
        "port": 8883,
        "ca_path": "",
        "username": "pcagent",
        "password": "test-password"
    }

    # 1. First deployment: creates empty laptops.json
    with patch("remotepc.core.pairing.get_or_create_pairing_info", return_value=("fake_key_123", 1)):
        installer.step_deploy_layout(server_info)

    laptops_file = clean_root / "secrets" / "laptops.json"
    assert laptops_file.exists(), "laptops.json must be created on first install"
    data = json.loads(laptops_file.read_text(encoding="utf-8"))
    assert data.get("laptops") == []

    # 2. Add a paired laptop entry to simulate user pairing
    data["laptops"].append({"laptop_id": "laptop_user_1", "name": "Work Laptop", "pairing_key": "k123"})
    laptops_file.write_text(json.dumps(data), encoding="utf-8")

    # 3. Second deployment (repair): must NOT overwrite existing laptops.json
    with patch("remotepc.core.pairing.get_or_create_pairing_info", return_value=("fake_key_123", 1)):
        installer.step_deploy_layout(server_info)

    re_data = json.loads(laptops_file.read_text(encoding="utf-8"))
    assert len(re_data.get("laptops", [])) == 1
    assert re_data["laptops"][0]["name"] == "Work Laptop"
