"""
Unit Tests: Watchdog Made Visible & Fair (tests/test_watchdog_fairness.py)

Validates Milestone M8 Part 4 requirements:
1. Setting 'keep_remote_service_running': when False, watchdog does NOT restart or reinstall RustDesk.
2. User Tray Stop Detection: when RustDesk service is stopped with exit code 0 and interactive
   users are logged on, watchdog respects the choice, pauses itself (keep_remote_service_running=False),
   and does not restart the service.
3. Abnormal Crash / Boot Failure: when RustDesk stops with non-zero exit code or fails during
   unattended boot, watchdog auto-repairs, starts the service, and logs an auto-repair notice for PC App.
4. Repair Notice: PC App can retrieve and dismiss the repair notice.
"""

import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from pc_agent.reporter import (
    PCStatusReporter,
    is_watchdog_enabled,
    set_watchdog_enabled,
    record_repair_notice
)
from pc_app.core.rustdesk_manager import RustDeskManager


@pytest.fixture
def config_dir(tmp_path):
    cfg_file = tmp_path / "local_pc_config.json"
    cfg_file.write_text(json.dumps({"keep_remote_service_running": True}), encoding="utf-8")
    with patch("pc_agent.reporter.CANDIDATE_CONFIG_DIRS", [tmp_path]):
        yield tmp_path


def test_watchdog_disabled_setting_leaves_service_untouched(config_dir):
    """When keep_remote_service_running is False, watchdog exits immediately without touching service."""
    set_watchdog_enabled(False)
    assert is_watchdog_enabled() is False

    reporter = PCStatusReporter.__new__(PCStatusReporter)

    with patch("pc_agent.reporter.is_watchdog_enabled", return_value=False), \
         patch("subprocess.run") as mock_subproc:

        reporter.ensure_rustdesk_service_running_and_synced()

        # subprocess.run should never be invoked to query or start sc.exe
        mock_subproc.assert_not_called()


def test_user_tray_stop_pauses_watchdog(config_dir):
    """
    When service exits cleanly (WIN32_EXIT_CODE: 0) while a user is logged on,
    watchdog pauses itself and sets keep_remote_service_running = False.
    """
    reporter = PCStatusReporter.__new__(PCStatusReporter)

    # Mock sc queryex output showing STOPPED with clean exit code 0
    sc_queryex_out = """
SERVICE_NAME: RustDesk 
        TYPE               : 10  WIN32_OWN_PROCESS  
        STATE              : 1  STOPPED 
        WIN32_EXIT_CODE    : 0  (0x0)
        SERVICE_EXIT_CODE  : 0  (0x0)
"""
    mock_rd_exe = config_dir / "rustdesk.exe"
    mock_rd_exe.touch()

    with patch("pc_agent.reporter.is_watchdog_enabled", return_value=True), \
         patch("pc_agent.reporter.set_watchdog_enabled") as mock_set_enabled, \
         patch("subprocess.run") as mock_subproc, \
         patch("psutil.users", return_value=[MagicMock(name="TestUser")]), \
         patch("pathlib.Path.exists", return_value=True):

        mock_subproc.return_value = MagicMock(returncode=0, stdout=sc_queryex_out, stderr="")

        reporter.ensure_rustdesk_service_running_and_synced()

        # Should detect user stop and pause watchdog
        mock_set_enabled.assert_called_once_with(False, reason="Service was stopped from the RustDesk system tray.")

        # Should NOT run 'net start RustDesk'
        for call_args in mock_subproc.call_args_list:
            cmd = call_args[0][0]
            assert "start" not in cmd or "net" not in cmd[0]


def test_abnormal_crash_triggers_repair_and_notice(config_dir):
    """
    When service exits abnormally (WIN32_EXIT_CODE: 1067) or crashes,
    watchdog restarts service and records an auto-repair notice.
    """
    reporter = PCStatusReporter.__new__(PCStatusReporter)

    sc_crash_out = """
SERVICE_NAME: RustDesk 
        TYPE               : 10  WIN32_OWN_PROCESS  
        STATE              : 1  STOPPED 
        WIN32_EXIT_CODE    : 1067  (0x42B)
        SERVICE_EXIT_CODE  : 0  (0x0)
"""
    mock_rd_exe = config_dir / "rustdesk.exe"
    mock_rd_exe.touch()

    with patch("pc_agent.reporter.is_watchdog_enabled", return_value=True), \
         patch("pc_agent.reporter.record_repair_notice") as mock_record_notice, \
         patch("subprocess.run") as mock_subproc, \
         patch("psutil.users", return_value=[MagicMock(name="TestUser")]), \
         patch("pathlib.Path.exists", return_value=True), \
         patch.object(reporter, "sync_rustdesk_password_if_needed"):

        mock_subproc.return_value = MagicMock(returncode=0, stdout=sc_crash_out, stderr="")

        reporter.ensure_rustdesk_service_running_and_synced()

        # Should record an auto-repair notice
        mock_record_notice.assert_called_once_with(
            "Restarted service",
            "RustDesk remote access service was not running and has been automatically restarted."
        )


def test_repair_notice_retrieval_and_dismissal(tmp_path):
    """Manager correctly loads and dismisses repair notices."""
    mgr = RustDeskManager()
    notice_file = tmp_path / "repair_notice.json"
    notice_file.write_text(json.dumps({
        "timestamp": "2026-11-16 23:45:00",
        "action": "Restarted service",
        "detail": "Recovered from crash",
        "acknowledged": False
    }), encoding="utf-8")

    with patch("pc_agent.reporter.CANDIDATE_CONFIG_DIRS", [tmp_path]):
        notice = mgr.get_repair_notice()
        assert notice is not None
        assert notice["action"] == "Restarted service"
        assert notice["acknowledged"] is False

        # Dismiss notice
        mgr.dismiss_repair_notice()
        assert mgr.get_repair_notice() is None
