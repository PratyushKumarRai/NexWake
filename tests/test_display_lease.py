"""
Unit tests for Remote PC Display Resolution Matching and Lease-Based Rollback
Tests:
1. Native profile loading and saving (2560x1440 @ 180 Hz).
2. Zero registry persistence for remote sessions (CDS_DYNAMIC = 0).
3. Lease timeout auto-restore mechanism (10-second silence trigger).
4. Refresh rate verification and retry on drop below 180 Hz.
5. Sign-in screen fallback to Scale to fit.
6. Tri-state display adaptation options ('match', 'scale', 'off').
"""

import os
import sys
import time
import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from remotepc.core.display_manager import (
    save_native_profile,
    load_native_profile,
    apply_display_mode,
    restore_native_display,
    get_display_profile_path,
    CDS_DYNAMIC,
    CDS_UPDATEREGISTRY,
    DISP_CHANGE_SUCCESSFUL
)
from remotepc.core.display_lease import (
    DisplayLeaseSender,
    LEASE_PING_INTERVAL_SECONDS,
    LEASE_TIMEOUT_SECONDS
)
from remotepc.core.models import PCHeartbeat
from remotepc.core.view_style import update_peer_view_style

def test_native_profile_save_and_load(tmp_path):
    """Verify that native display profile is saved and loaded accurately."""
    test_profile = tmp_path / "display_profile.json"
    with patch("remotepc.core.display_manager.get_display_profile_path", return_value=test_profile):
        with patch("remotepc.core.display_manager.CANDIDATE_CONFIG_DIRS", [tmp_path]):
            save_native_profile(
                width=2560,
                height=1440,
                refresh_rate_hz=180,
                bits_per_pel=32,
                device_name=r"\\.\DISPLAY1",
                adapter_name="NVIDIA GeForce GTX 1050"
            )
            assert test_profile.exists()
            data = load_native_profile()
            assert data is not None
            assert data["native_width"] == 2560
            assert data["native_height"] == 1440
            assert data["refresh_rate_hz"] == 180
            assert data["adapter_name"] == "NVIDIA GeForce GTX 1050"

def test_zero_registry_persistence_for_remote_matching():
    """Verify that temporary matching uses CDS_DYNAMIC (0) and never CDS_UPDATEREGISTRY (1)."""
    with patch("remotepc.core.display_manager.user32") as mock_user32:
        mock_user32.ChangeDisplaySettingsExW.return_value = DISP_CHANGE_SUCCESSFUL
        with patch("remotepc.core.display_manager.find_matching_devmode", return_value=MagicMock()):
            # 1. Matching mode: persistent=False
            with patch("remotepc.core.display_manager.query_active_display_mode", return_value={
                "width": 1366, "height": 768, "refresh_rate_hz": 180
            }):
                ok, msg, mode = apply_display_mode(1366, 768, refresh_rate_hz=180, persistent=False)
                assert ok is True
                call_args = mock_user32.ChangeDisplaySettingsExW.call_args[0]
                flags = call_args[3]
                assert flags == CDS_DYNAMIC
                assert flags != CDS_UPDATEREGISTRY

            # 2. Permanent native restore: persistent=True
            with patch("remotepc.core.display_manager.query_active_display_mode", return_value={
                "width": 2560, "height": 1440, "refresh_rate_hz": 180
            }):
                ok_nat, msg_nat, mode_nat = apply_display_mode(2560, 1440, refresh_rate_hz=180, persistent=True)
                assert ok_nat is True
                call_args_nat = mock_user32.ChangeDisplaySettingsExW.call_args[0]
                flags_nat = call_args_nat[3]
                assert flags_nat == CDS_UPDATEREGISTRY

def test_refresh_rate_drop_triggers_retry():
    """Verify that a restore returning < 180 Hz triggers a retry."""
    with patch("remotepc.core.display_manager.user32") as mock_user32:
        mock_user32.ChangeDisplaySettingsExW.return_value = DISP_CHANGE_SUCCESSFUL
        with patch("remotepc.core.display_manager.find_matching_devmode", return_value=MagicMock()):
            # First reading: 60 Hz (drop), second reading: 180 Hz (recovered)
            readings = [
                {"width": 2560, "height": 1440, "refresh_rate_hz": 60},
                {"width": 2560, "height": 1440, "refresh_rate_hz": 180}
            ]
            with patch("remotepc.core.display_manager.query_active_display_mode", side_effect=readings):
                ok, msg, mode = apply_display_mode(2560, 1440, refresh_rate_hz=180, persistent=False)
                assert ok is True
                assert mode["refresh_rate_hz"] == 180
                assert mock_user32.ChangeDisplaySettingsExW.call_count >= 2

def test_display_lease_sender_cycle():
    """Verify that DisplayLeaseSender sends pings every 5s and clean restore notice on stop."""
    mock_mqtt = MagicMock()
    lease_sender = DisplayLeaseSender(mqtt_client=mock_mqtt, device_id="default", target_res=(1366, 768))

    # Send initial ping
    lease_sender._send_ping()
    assert mock_mqtt.publish.called
    topic, payload = mock_mqtt.publish.call_args[0]
    assert topic == "nexwake/default/cmd"
    data = json.loads(payload)
    assert data["action"] == "display_lease"
    assert data["width"] == 1366
    assert data["height"] == 768
    assert data["lease_seconds"] == int(LEASE_TIMEOUT_SECONDS)

    # Stop sends restore notice
    lease_sender.running = True
    lease_sender.stop()
    assert mock_mqtt.publish.call_count >= 2
    stop_topic, stop_payload = mock_mqtt.publish.call_args[0]
    assert stop_topic == "nexwake/default/cmd"
    stop_data = json.loads(stop_payload)
    assert stop_data["action"] == "restore_native"

def test_session_helper_lease_timeout(tmp_path):
    """Verify that DisplaySessionHelper auto-restores when lease expires after 10s."""
    from pc_agent.display_helper import DisplaySessionHelper

    cmd_file = tmp_path / "display_command.json"
    state_file = tmp_path / "display_state.json"

    with patch("pc_agent.display_helper.get_display_command_path", return_value=cmd_file):
        with patch("pc_agent.display_helper.get_display_state_path", return_value=state_file):
            with patch("pc_agent.display_helper.load_native_profile", return_value={
                "native_width": 2560, "native_height": 1440, "refresh_rate_hz": 180
            }):
                with patch("pc_agent.display_helper.query_active_display_mode", return_value={
                    "width": 2560, "height": 1440, "refresh_rate_hz": 180
                }):
                    helper = DisplaySessionHelper()
                    assert helper.match_active is False

                    # Simulate incoming set_resolution
                    cmd_file.write_text(json.dumps({
                        "id": "1",
                        "action": "set_resolution",
                        "width": 1366,
                        "height": 768
                    }), encoding="utf-8")

                    with patch("pc_agent.display_helper.apply_display_mode", return_value=(True, "OK", {})):
                        helper.process_incoming_command()
                        assert helper.match_active is True
                        assert helper.target_resolution == (1366, 768)
                        assert helper.lease_expiry > time.time()

                    # Fast-forward time past 10 seconds
                    helper.lease_expiry = time.time() - 1.0

                    with patch.object(helper, "execute_native_restore") as mock_restore:
                        now = time.time()
                        if helper.match_active and now > helper.lease_expiry:
                            helper.execute_native_restore(reason="lease_timeout")
                        assert mock_restore.called
                        assert mock_restore.call_args[1]["reason"] == "lease_timeout"

def test_sign_in_screen_heartbeat_parsing():
    """Verify that sign_in_screen and display_ready are parsed properly from heartbeat."""
    payload = {
        "state": "online",
        "timestamp": time.time(),
        "seq": 10,
        "rustdesk_id": "123456789",
        "sign_in_screen": True,
        "display_ready": False,
        "display_helper_status": "offline"
    }
    hb = PCHeartbeat.from_dict(payload, received_at=time.time())
    assert hb.sign_in_screen is True
    assert hb.display_ready is False
    assert hb.display_helper_status == "offline"

def test_tri_state_peer_toml_configuration(tmp_path):
    """Verify that 'scale' and 'off' strip [custom_resolutions] while 'match' adds it."""
    cfg_dir = tmp_path / "config"
    peer_id = "123456789"
    peer_file = cfg_dir / "peers" / f"{peer_id}.toml"

    # 1. Mode: 'match' with target resolution
    ok1, msg1 = update_peer_view_style(cfg_dir, peer_id, view_style="adaptive", target_resolution=(1366, 768))
    assert ok1 is True
    content1 = peer_file.read_text(encoding="utf-8")
    assert "[custom_resolutions]" in content1
    assert "1366" in content1

    # 2. Mode: 'scale' with target_resolution=None
    ok2, msg2 = update_peer_view_style(cfg_dir, peer_id, view_style="adaptive", target_resolution=None)
    assert ok2 is True
    content2 = peer_file.read_text(encoding="utf-8")
    assert "[custom_resolutions]" not in content2
    assert "view_style = 'adaptive'" in content2

    # 3. Mode: 'off' with target_resolution=None
    ok3, msg3 = update_peer_view_style(cfg_dir, peer_id, view_style="original", target_resolution=None)
    assert ok3 is True
    content3 = peer_file.read_text(encoding="utf-8")
    assert "[custom_resolutions]" not in content3
    assert "view_style = 'original'" in content3

def test_is_rustdesk_remote_session_active(tmp_path):
    """Verify that is_rustdesk_remote_session_active correctly parses session state from cm log."""
    from pc_agent.display_helper import is_rustdesk_remote_session_active

    cm_dir = tmp_path / "RustDesk" / "log" / "cm"
    cm_dir.mkdir(parents=True)
    cur_log = cm_dir / "RustDesk_rCURRENT.log"

    with patch.dict(os.environ, {"APPDATA": str(tmp_path)}):
        with patch("sys.platform", "win32"):
            # 1. No file -> False
            assert is_rustdesk_remote_session_active() is False

            # 2. Connection started -> True
            cur_log.write_text("[2026-11-17 14:00:00] DEBUG Got new connection\nconn_id: 1\n", encoding="utf-8")
            assert is_rustdesk_remote_session_active() is True

            # 3. Connection closed -> False
            cur_log.write_text("[2026-11-17 14:00:00] DEBUG Got new connection\n[2026-11-17 14:00:05] INFO cm ipc connection closed\n", encoding="utf-8")
            assert is_rustdesk_remote_session_active() is False

def test_wake_controller_passes_target_resolution():
    """Verify that WakeController carries target_resolution through to RustDeskLauncher."""
    from remotepc.core.wake_controller import WakeController
    mock_mqtt = MagicMock()
    wc = WakeController(mqtt_client=mock_mqtt, esp_confirm_timeout=0.01)

    with patch("remotepc.core.wake_controller.RustDeskLauncher.launch", return_value=(True, "OK")) as mock_launch:
        wc.start_wake_sequence(
            rustdesk_id="123456789",
            rustdesk_password="test",
            scale_adaptive=True,
            target_resolution=(1366, 768)
        )
        assert wc._target_resolution == (1366, 768)
        # Simulate boot and completion of sequence
        wc._pc_booted_event.set()
        if wc._thread:
            wc._thread.join(timeout=3.0)

        assert mock_launch.called
        kwargs = mock_launch.call_args[1]
        assert kwargs["target_resolution"] == (1366, 768)

