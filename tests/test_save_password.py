"""
Unit tests for tools/save_password.py
Validates password entry and keyring storage with hidden input.
"""

from unittest.mock import patch, MagicMock
from tools.save_password import main

def test_save_password_success():
    with patch("getpass.getpass", return_value="SecretPass123"), \
         patch("keyring.set_password") as mock_set:
        main()
        mock_set.assert_called_once_with("NexWake_RustDesk", "default", "SecretPass123")

def test_save_password_empty_exits():
    with patch("getpass.getpass", return_value="   "), \
         patch("sys.exit") as mock_exit:
        main()
        mock_exit.assert_called_once_with(1)
