"""
Integration & Security Tests: RustDesk Password Auto-Sync (tests/test_password_sync.py)

Covers M7.6 Acceptance Requirements:
1. Determinism and agreement between PC and laptop derivations
2. Rotation produces different passwords
3. Wrong key produces different password and fails validation
4. Missing pairing key reports clear, un-guessed error message
5. Offline laptop catches up upon receiving retained heartbeat with higher pw_version
6. Heartbeat payload parsing (both with pw_version present and legacy absent)
7. Strict log and console sanitization: neither pairing key nor passwords ever printed or logged
"""

import io
import os
import json
import logging
from unittest.mock import patch, MagicMock
from pathlib import Path
import pytest

from remotepc.core.pairing import (
    generate_pairing_key,
    derive_rustdesk_password,
    get_or_create_pairing_info,
    save_pairing_info
)
from remotepc.core.models import PCHeartbeat, SystemStateResult, DeviceState
from remotepc.core.config_store import ConfigStore, KEYRING_PAIRING_SERVICE, KEYRING_RUSTDESK_SERVICE
from laptop.worker import DashboardWorker
from pc_agent.reporter import PCStatusReporter, SecretFilter


def test_pc_and_laptop_derive_identical_passwords():
    """Both PC and laptop using the same pairing key and version derive the exact same password."""
    shared_pairing_key = generate_pairing_key()
    version = 3

    pc_derived_pwd = derive_rustdesk_password(shared_pairing_key, version)
    laptop_derived_pwd = derive_rustdesk_password(shared_pairing_key, version)

    assert pc_derived_pwd == laptop_derived_pwd
    assert len(pc_derived_pwd) == 24


def test_wrong_key_produces_mismatch():
    """Laptop with an invalid / mismatched key derives a different password."""
    pc_key = generate_pairing_key()
    wrong_laptop_key = generate_pairing_key()

    pc_pwd = derive_rustdesk_password(pc_key, version=2)
    laptop_pwd = derive_rustdesk_password(wrong_laptop_key, version=2)

    assert pc_pwd != laptop_pwd


def test_missing_key_reported_clearly(tmp_path):
    """When the laptop lacks a pairing key, sync reports a clear, un-guessed error."""
    store = ConfigStore(config_dir=tmp_path)
    with patch("keyring.get_password", return_value=None):
        ok, msg = store.sync_rustdesk_password(target_version=2)
        assert ok is False
        assert msg == "This laptop is not paired with the PC. Re-import the kit."


def test_offline_laptop_syncs_on_reconnect(tmp_path):
    """
    Scenario:
    1. Laptop was at v1.
    2. PC rotates password to v2 while laptop is offline.
    3. Laptop comes online, receives retained heartbeat with pw_version=2.
    4. Worker automatically syncs RustDesk password to v2 in keyring.
    """
    shared_key = generate_pairing_key()
    store = ConfigStore(config_dir=tmp_path)
    store.config.pw_version = 1

    stored_passwords = {
        (KEYRING_PAIRING_SERVICE, "pairing_key"): shared_key,
        (KEYRING_RUSTDESK_SERVICE, "default"): derive_rustdesk_password(shared_key, version=1)
    }

    def mock_get(service, username):
        return stored_passwords.get((service, username))

    def mock_set(service, username, password):
        stored_passwords[(service, username)] = password

    with patch("keyring.get_password", side_effect=mock_get), \
         patch("keyring.set_password", side_effect=mock_set):

        worker = DashboardWorker(config_store=store)

        # Simulate arriving retained heartbeat from PC reporting pw_version=2
        retained_payload = {
            "state": "online",
            "timestamp": 1794820000,
            "seq": 45,
            "hostname": "HostPC",
            "uptime_seconds": 1200,
            "cpu_percent": 4.1,
            "ram_percent": 35.0,
            "rustdesk_id": "123456789",
            "pw_version": 2
        }

        worker._on_pc_status_raw(retained_payload, now=1794820001.0, raw_payload=json.dumps(retained_payload))

        # Verification: ConfigStore updated to v2
        assert store.config.pw_version == 2

        # Verification: Keyring now holds the v2 derived password
        expected_v2_pwd = derive_rustdesk_password(shared_key, version=2)
        actual_stored_pwd = stored_passwords[(KEYRING_RUSTDESK_SERVICE, "default")]
        assert actual_stored_pwd == expected_v2_pwd
        assert actual_stored_pwd != derive_rustdesk_password(shared_key, version=1)


def test_heartbeat_payload_parsing_with_and_without_pw_version():
    """Verify PCHeartbeat accurately maps pw_version when present and defaults to None when absent."""
    # 1. Modern payload with pw_version
    payload_modern = {
        "state": "online",
        "timestamp": 1794820000,
        "seq": 10,
        "rustdesk_id": "123456789",
        "pw_version": 4
    }
    hb_modern = PCHeartbeat.from_dict(payload_modern, received_at=1794820001.0)
    assert hb_modern.pw_version == 4

    # 2. String representation of pw_version
    payload_str_v = {
        "state": "online",
        "pw_version": "5"
    }
    hb_str_v = PCHeartbeat.from_dict(payload_str_v, received_at=1794820001.0)
    assert hb_str_v.pw_version == 5

    # 3. Legacy broker payload without pw_version
    payload_legacy = {
        "state": "online",
        "timestamp": 1794820000,
        "seq": 10,
        "rustdesk_id": "123456789"
    }
    hb_legacy = PCHeartbeat.from_dict(payload_legacy, received_at=1794820001.0)
    assert hb_legacy.pw_version is None


def test_secrets_never_logged_or_printed(tmp_path, capsys):
    """
    Strict Security Hygiene Check:
    Verify that neither the 256-bit pairing key nor the derived password appears
    in any log file, console stream, or MQTT status payload.
    """
    secret_key = "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90"
    secret_pwd = derive_rustdesk_password(secret_key, version=1)

    log_buffer = io.StringIO()
    handler = logging.StreamHandler(log_buffer)
    handler.addFilter(SecretFilter())

    test_logger = logging.getLogger("test_security_sanitization")
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    # Log messages that attempt to output sensitive data
    test_logger.info('Updating config with pairing_key="%s"', secret_key)
    test_logger.info('Setting password: password="%s"', secret_pwd)
    test_logger.info('CLI execution: rustdesk.exe --password %s', secret_pwd)

    handler.flush()
    logged_content = log_buffer.getvalue()

    # Neither secret key nor derived password must appear in plain text
    assert secret_key not in logged_content, "Plaintext pairing key leaked in log!"
    assert secret_pwd not in logged_content, "Plaintext derived password leaked in log!"

    # Must contain masked indicators
    assert "******" in logged_content

    # Check that PCStatusReporter payload never bundles key or password
    reporter = PCStatusReporter.__new__(PCStatusReporter)
    reporter.seq = 1
    reporter.hostname = "TestPC"
    reporter.rustdesk_id = "123456789"

    with patch("pc_agent.reporter.get_pw_version", return_value=1):
        payload_str = reporter.build_status_payload("online")
        payload_doc = json.loads(payload_str)

        assert "pw_version" in payload_doc
        assert payload_doc["pw_version"] == 1
        assert "password" not in payload_doc
        assert "pairing_key" not in payload_doc
        assert secret_key not in payload_str
        assert secret_pwd not in payload_str


def test_clear_peer_cached_password(tmp_path):
    """Ensure clear_peer_cached_password strips remembered password from peer config."""
    from remotepc.core.view_style import clear_peer_cached_password
    peers_dir = tmp_path / "peers"
    peers_dir.mkdir(parents=True, exist_ok=True)
    peer_file = peers_dir / "123456789.toml"

    peer_file.write_text(
        "password = 'stale_old_password'\n"
        "view_style = 'adaptive'\n"
        "custom_fps = 60\n",
        encoding="utf-8"
    )

    modified = clear_peer_cached_password(tmp_path, "123456789")
    assert modified is True

    result_content = peer_file.read_text(encoding="utf-8")
    assert "password" not in result_content
    assert "view_style = 'adaptive'" in result_content
    assert "custom_fps = 60" in result_content


def test_reporter_sync_rustdesk_password_service(tmp_path):
    """Ensure PCStatusReporter invokes rustdesk.exe --password with derived password as SYSTEM."""
    from unittest.mock import MagicMock
    reporter = PCStatusReporter.__new__(PCStatusReporter)

    mock_pairing_info = {"pairing_key": generate_pairing_key(), "pw_version": 2}
    info_file = tmp_path / "pairing_info.json"
    info_file.write_text(json.dumps(mock_pairing_info), encoding="utf-8")

    fake_exe = tmp_path / "rustdesk.exe"
    fake_exe.touch()

    with patch("pc_agent.reporter.get_all_candidate_secret_dirs", return_value=[tmp_path]), \
         patch("pc_agent.reporter.CANDIDATE_SECRET_DIRS", [tmp_path]), \
         patch("subprocess.run") as mock_subproc:

        mock_subproc.return_value = MagicMock(returncode=0, stdout="Success", stderr="")

        # Patch rd_candidates to use fake_exe
        with patch("pathlib.Path.exists", return_value=True):
            reporter.sync_rustdesk_password_if_needed()

        assert getattr(reporter, "_applied_pw_version", None) == 2


def test_reporter_ensure_rustdesk_service_running_and_synced(tmp_path):
    """Ensure watchdog detects missing service, runs --install-service, configures auto-start, and starts service."""
    from unittest.mock import MagicMock, call
    reporter = PCStatusReporter.__new__(PCStatusReporter)

    mock_pairing_info = {"pairing_key": generate_pairing_key(), "pw_version": 1}
    info_file = tmp_path / "pairing_info.json"
    info_file.write_text(json.dumps(mock_pairing_info), encoding="utf-8")

    fake_exe = tmp_path / "rustdesk.exe"
    fake_exe.touch()

    executed_cmds = []

    def mock_run(cmd, *args, **kwargs):
        cmd_str = " ".join(str(c) for c in cmd)
        executed_cmds.append(cmd_str)
        # First query: service missing
        if "query" in cmd and len([c for c in executed_cmds if "query" in c]) == 1:
            return MagicMock(returncode=1060, stdout="", stderr="The specified service does not exist")
        # Second query after install: running
        if "query" in cmd:
            return MagicMock(returncode=0, stdout="STATE: 4 RUNNING", stderr="")
        return MagicMock(returncode=0, stdout="Success", stderr="")

    with patch("sys.platform", "win32"), \
         patch("pc_agent.reporter.get_all_candidate_secret_dirs", return_value=[tmp_path]), \
         patch("pc_agent.reporter.CANDIDATE_SECRET_DIRS", [tmp_path]), \
         patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run", side_effect=mock_run):

        reporter.ensure_rustdesk_service_running_and_synced()

    # Verify that install-service, auto-start, and failure recovery were executed
    assert any("--install-service" in c for c in executed_cmds)
    assert any("start= auto" in c for c in executed_cmds)
    assert any("failure RustDesk" in c for c in executed_cmds)
    assert getattr(reporter, "_applied_pw_version", None) == 1


def test_get_pw_version_selects_highest_version(tmp_path):
    """Ensure get_pw_version scans all directories and selects the highest pw_version."""
    from pc_agent.reporter import get_pw_version

    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()

    (dir1 / "pairing_info.json").write_text(json.dumps({"pairing_key": "k1", "pw_version": 1}), encoding="utf-8")
    (dir2 / "pairing_info.json").write_text(json.dumps({"pairing_key": "k1", "pw_version": 3}), encoding="utf-8")

    with patch("pc_agent.reporter.get_all_candidate_secret_dirs", return_value=[dir1, dir2]):
        assert get_pw_version() == 3


def test_load_pairing_info_selects_highest_version(tmp_path):
    """Ensure load_pairing_info in pairing.py returns the record with the maximum pw_version."""
    from remotepc.core.pairing import load_pairing_info

    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()

    (dir1 / "pairing_info.json").write_text(json.dumps({"pairing_key": "k_old", "pw_version": 1}), encoding="utf-8")
    (dir2 / "pairing_info.json").write_text(json.dumps({"pairing_key": "k_new", "pw_version": 2}), encoding="utf-8")

    with patch("remotepc.core.pairing.CANDIDATE_SECRET_DIRS", [dir1, dir2]):
        info = load_pairing_info()
        assert info is not None
        assert info["pw_version"] == 2
        assert info["pairing_key"] == "k_new"


def test_sync_rustdesk_password_updates_programdata_on_higher_version(tmp_path):
    """When a higher pw_version is found in user AppData, auto-sync to ProgramData and apply."""
    from unittest.mock import MagicMock
    reporter = PCStatusReporter.__new__(PCStatusReporter)

    progdata_dir = tmp_path / "ProgramData" / "secrets"
    appdata_dir = tmp_path / "AppData" / "secrets"
    progdata_dir.mkdir(parents=True)
    appdata_dir.mkdir(parents=True)

    shared_key = generate_pairing_key()
    (progdata_dir / "pairing_info.json").write_text(json.dumps({"pairing_key": shared_key, "pw_version": 1}), encoding="utf-8")
    (appdata_dir / "pairing_info.json").write_text(json.dumps({"pairing_key": shared_key, "pw_version": 2}), encoding="utf-8")

    with patch("pc_agent.reporter.get_all_candidate_secret_dirs", return_value=[progdata_dir, appdata_dir]), \
         patch("pathlib.Path.exists", return_value=True), \
         patch("subprocess.run") as mock_subproc:

        mock_subproc.return_value = MagicMock(returncode=0, stdout="Success", stderr="")

        # Patch progdata_pairing to point to test progdata_dir
        with patch("pc_agent.reporter.Path", side_effect=lambda p: progdata_dir / "pairing_info.json" if "ProgramData" in str(p) else Path(p)):
            reporter.sync_rustdesk_password_if_needed()

        assert getattr(reporter, "_applied_pw_version", None) == 2
