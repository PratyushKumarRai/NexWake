"""
Unit & Contract Tests for PC App (tests/test_pc_app.py)
Validates WakeConfigurator parsers using REAL captured PC hardware fixtures,
checklist evaluation, single-object vs list JSON normalization, and server diagnostics.
"""

import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from pc_app.platforms.windows import WindowsWakeConfigurator, parse_ps_json
from pc_app.core.checklist_evaluator import ReadinessEvaluator
from pc_app.core.server_tester import ServerConnectionTester
from pc_app.core.agent_manager import AgentManager

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "pc"

def test_parse_ps_json_single_vs_list_normalization():
    """Verify handling of PowerShell's single-object (dict) vs array (list) output."""
    # Single object (as returned by ConvertTo-Json when 1 item matches)
    single_json = '{"Name": "RustDesk", "Status": 4}'
    parsed_single = parse_ps_json(single_json)
    assert isinstance(parsed_single, list)
    assert len(parsed_single) == 1
    assert parsed_single[0]["Name"] == "RustDesk"

    # Multiple objects (array)
    array_json = '[{"Name": "Ethernet"}, {"Name": "Wi-Fi"}]'
    parsed_array = parse_ps_json(array_json)
    assert isinstance(parsed_array, list)
    assert len(parsed_array) == 2
    assert parsed_array[0]["Name"] == "Ethernet"

    # Empty / whitespace output
    assert parse_ps_json("") == []
    assert parse_ps_json("   ") == []

def test_wake_configurator_with_real_netadapter_fixture():
    """Verify network adapter parsing against the real captured get_netadapter.json fixture."""
    fixture_path = FIXTURES_DIR / "get_netadapter.json"
    assert fixture_path.exists(), "Fixture get_netadapter.json must exist"

    raw_data = fixture_path.read_text(encoding="utf-8-sig")
    configurator = WindowsWakeConfigurator()

    with patch.object(configurator, "_run_ps", return_value=(0, raw_data, "")):
        adapters = configurator.get_wired_adapters()
        assert len(adapters) == 1
        wired = adapters[0]
        assert wired["Name"] == "Ethernet"
        assert wired["InterfaceDescription"] == "Realtek PCIe FE Family Controller"
        assert wired["Status"] == "Up"
        assert wired["MacAddress"] == "AA-BB-CC-DD-EE-FF"

        primary = configurator.get_primary_wired_adapter()
        assert primary is not None
        assert primary["Name"] == "Ethernet"

def test_wake_configurator_with_real_advanced_properties_fixture():
    """Verify WoL advanced properties against real get_netadapter_advanced.json fixture."""
    fixture_path = FIXTURES_DIR / "get_netadapter_advanced.json"
    assert fixture_path.exists(), "Fixture get_netadapter_advanced.json must exist"

    raw_data = fixture_path.read_text(encoding="utf-8-sig")
    configurator = WindowsWakeConfigurator()

    with patch.object(configurator, "_run_ps", return_value=(0, raw_data, "")):
        # Wake on Magic Packet is 1 (Enabled) on this PC
        is_magic = configurator.is_wake_on_magic_packet_enabled("Ethernet")
        assert is_magic is True

        # Wake on Pattern Match is 1 (Enabled), which means spurious wakeup prevention is NOT satisfied (should be 0)
        is_pattern_off = configurator.is_wake_on_pattern_disabled("Ethernet")
        assert is_pattern_off is False

        # Realtek WolShutdownLinkSpeed is 2 ("Not Speed Down"), which satisfies shutdown WoL
        is_shutdown = configurator.is_shutdown_wol_enabled("Ethernet")
        assert is_shutdown is True

def test_wake_configurator_with_real_hiberboot_fixture():
    """Verify Fast Startup check against real hiberboot.json fixture."""
    fixture_path = FIXTURES_DIR / "hiberboot.json"
    assert fixture_path.exists(), "Fixture hiberboot.json must exist"

    raw_data = fixture_path.read_text(encoding="utf-8-sig")
    configurator = WindowsWakeConfigurator()

    with patch.object(configurator, "_run_ps", return_value=(0, raw_data, "")):
        is_fast_off = configurator.is_fast_startup_disabled()
        assert is_fast_off is True

def test_wake_configurator_with_real_rustdesk_service_fixture():
    """Verify RustDesk service check against real rustdesk_service.json fixture."""
    fixture_path = FIXTURES_DIR / "rustdesk_service.json"
    assert fixture_path.exists(), "Fixture rustdesk_service.json must exist"

    raw_data = fixture_path.read_text(encoding="utf-8-sig")
    configurator = WindowsWakeConfigurator()

    with patch.object(configurator, "_run_ps", return_value=(0, raw_data, "")):
        is_running, msg = configurator.is_rustdesk_service_running()
        assert is_running is True
        assert "running" in msg.lower()

def test_readiness_evaluator_all_eight_rows():
    """Verify that ReadinessEvaluator builds all 8 required checklist rows."""
    mock_config = MagicMock(spec=WindowsWakeConfigurator)
    mock_config.get_primary_wired_adapter.return_value = {
        "Name": "Ethernet",
        "InterfaceDescription": "Realtek PCIe FE Family Controller",
        "Status": "Up",
        "MacAddress": "AA-BB-CC-DD-EE-FF",
        "LinkSpeed": "100 Mbps"
    }
    mock_config.is_wake_on_magic_packet_enabled.return_value = True
    mock_config.is_wake_on_pattern_disabled.return_value = True
    mock_config.is_shutdown_wol_enabled.return_value = True
    mock_config.is_fast_startup_disabled.return_value = True
    mock_config.is_status_agent_installed.return_value = (True, "Installed")
    mock_config.get_status_agent_details.return_value = {
        "installed": True, "running": True, "reporting": True, "age_seconds": 5, "started_at_last_boot": True
    }
    mock_config.is_rustdesk_service_running.return_value = (True, "Running")
    mock_config.get_auto_login_status.return_value = (True, "Lock Screen active")

    evaluator = ReadinessEvaluator(mock_config)
    items, primary = evaluator.evaluate_all()

    assert len(items) == 8
    ids = [it.id for it in items]
    assert ids == [
        "wake_on_magic_packet",
        "wake_on_pattern",
        "shutdown_wol",
        "fast_startup",
        "status_agent",
        "rustdesk_service",
        "auto_login",
        "bios_note"
    ]

    # Verify BIOS note is marked as informational grey
    bios_row = next(it for it in items if it.id == "bios_note")
    assert bios_row.status == "grey"
    assert bios_row.can_fix is False
    assert "BIOS" in bios_row.explanation

def test_server_connection_tester_bad_login():
    """Verify plain language diagnostic reporting on bad login code 5."""
    with patch("paho.mqtt.client.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        def trigger_bad_login(host, port, keepalive):
            # Simulate bad login callback (rc=5)
            mock_client.on_connect(mock_client, None, {}, 5)

        mock_client.connect.side_effect = trigger_bad_login

        ok, msg = ServerConnectionTester.test_connection(
            host="192.0.2.1",
            port=8883,
            tls_mode="system",
            ca_path=None,
            username="bad_user",
            password="bad_password"
        )
        assert ok is False
        assert "Bad Login" in msg
        assert "rejected the pcagent username or password" in msg

def test_status_agent_truthful_states():
    """Verify that status_agent is green ONLY when reporting, amber when running but not reporting, and red when not started at boot."""
    mock_config = MagicMock(spec=WindowsWakeConfigurator)
    mock_config.get_primary_wired_adapter.return_value = {"Name": "Ethernet"}
    mock_config.is_wake_on_magic_packet_enabled.return_value = True
    mock_config.is_wake_on_pattern_disabled.return_value = True
    mock_config.is_shutdown_wol_enabled.return_value = True
    mock_config.is_fast_startup_disabled.return_value = True
    mock_config.is_rustdesk_service_running.return_value = (True, "Running")
    mock_config.get_auto_login_status.return_value = (True, "Lock Screen active")

    evaluator = ReadinessEvaluator(mock_config)

    # Case 1: Actively reporting -> Green
    mock_config.get_status_agent_details.return_value = {
        "installed": True, "running": True, "reporting": True, "age_seconds": 12, "started_at_last_boot": True
    }
    items, _ = evaluator.evaluate_all()
    agent_row = next(it for it in items if it.id == "status_agent")
    assert agent_row.status == "green"
    assert "yes (12s ago)" in agent_row.status_label

    # Case 2: Running but not reporting (e.g. offline/network down) -> Amber
    mock_config.get_status_agent_details.return_value = {
        "installed": True, "running": True, "reporting": False, "age_seconds": 95, "started_at_last_boot": True
    }
    items, _ = evaluator.evaluate_all()
    agent_row = next(it for it in items if it.id == "status_agent")
    assert agent_row.status == "amber"
    assert "Check internet connection" in agent_row.explanation
    assert agent_row.extra_action_name == "start_status_agent"

    # Case 3: Installed but did not start at last boot -> Red with plain warning
    mock_config.get_status_agent_details.return_value = {
        "installed": True, "running": False, "reporting": False, "age_seconds": None, "started_at_last_boot": False
    }
    items, _ = evaluator.evaluate_all()
    agent_row = next(it for it in items if it.id == "status_agent")
    assert agent_row.status == "red"
    assert "did not start at last boot" in agent_row.explanation
    assert agent_row.extra_action_name == "start_status_agent"

