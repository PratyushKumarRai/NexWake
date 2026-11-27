"""
Unit tests for pc_agent/manage_service.py
Validates task XML generation, admin checking, protected paths, and credential isolation.
"""

import json
from unittest.mock import patch
from pc_agent.manage_service import (
    generate_task_xml,
    is_admin,
    extract_pcagent_credentials,
    TASK_NAME
)

def test_generate_task_xml():
    xml = generate_task_xml("TestTask")
    assert "<URI>\\TestTask</URI>" in xml
    assert "<BootTrigger>" in xml
    assert "<Delay>PT15S</Delay>" in xml
    assert "<Interval>PT5M</Interval>" in xml
    assert "<RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>" in xml
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in xml
    assert "<RestartOnFailure>" in xml
    assert "S-1-5-18" in xml  # SYSTEM SID
    assert "reporter.py" in xml
    assert "ProgramData" in xml

def test_is_admin():
    with patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=1):
        assert is_admin() is True
    with patch("ctypes.windll.shell32.IsUserAnAdmin", return_value=0):
        assert is_admin() is False

def test_isolate_credentials_only_extracts_pcagent():
    mock_src_creds = {
        "host": "192.0.2.1",
        "port": 8883,
        "tls_mode": "ca",
        "users": {
            "esp32": {"password": "esp32_secret_password"},
            "pcagent": {"password": "pcagent_secret_password"},
            "laptop": {"password": "laptop_secret_password"}
        }
    }

    result = extract_pcagent_credentials(mock_src_creds)

    assert result["username"] == "pcagent"
    assert result["password"] == "pcagent_secret_password"
    assert result["host"] == "192.0.2.1"
    assert result["port"] == 8883

    # Ensure esp32 and laptop logins are completely absent
    serialized = json.dumps(result)
    assert "esp32" not in serialized
    assert "laptop" not in serialized
    assert "esp32_secret_password" not in serialized
    assert "laptop_secret_password" not in serialized

def test_verify_security_hardening_flags_dangerous_permissions():
    from pc_agent.manage_service import verify_security_hardening
    from unittest.mock import MagicMock

    # When icacls returns dangerous permission Users:(F)
    mock_run = MagicMock()
    mock_run.return_value.stdout = "C:\\ProgramData\\RemotePC\\agent BUILTIN\\Users:(F)"
    with patch("subprocess.run", mock_run), patch("pathlib.Path.exists", return_value=True):
        passed = verify_security_hardening()
        assert passed is False

