"""
Unit tests for tools/setup_rustdesk.py
Validates password generation, command generation, and configuration updates.
"""

from unittest.mock import patch, MagicMock
from pathlib import Path
from tools.setup_rustdesk import (
    generate_strong_password,
    set_permanent_password,
    configure_permanent_password_only
)

def test_generate_strong_password():
    pwd = generate_strong_password(16)
    assert len(pwd) == 16
    assert pwd.isalnum()
    # Check that another call produces different entropy
    pwd2 = generate_strong_password(16)
    assert pwd != pwd2

def test_set_permanent_password_masks_output():
    mock_res = MagicMock()
    mock_res.returncode = 0
    mock_res.stdout = "Password updated to MySecret1234 successfully"
    mock_res.stderr = ""

    with patch("subprocess.run", return_value=mock_res):
        success, safe_out = set_permanent_password(Path("fake_rustdesk.exe"), "MySecret1234")
        assert success is True
        assert "MySecret1234" not in safe_out
        assert "********" in safe_out
