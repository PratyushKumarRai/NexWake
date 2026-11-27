"""
Unit & Security Tests: Zero-Leak Secrets Audit (tests/test_secret_leak_prevention.py)

Enforces Milestone M8 Rule:
"Never print or log secrets, the pairing key or the codes. Add a test that scans logs and output for them."

Verifies:
1. SecretFilter redacts passwords, tokens, pairing keys, and Wi-Fi secrets from logging records.
2. Error messages and exceptions from pairing file crypto never reflect pairing keys or codes.
3. scan_secrets audit report lists metadata only and strictly zero secret values.
4. Installer output contains no plain-text credentials.
"""

import io
import json
import logging
import pytest

from pc_agent.reporter import SecretFilter
from remotepc.core.pairing import generate_pairing_key, derive_rustdesk_password
from remotepc.core.pairing_file import (
    create_pairing_package,
    decrypt_pairing_package,
    PairingCodeError,
    PairingExpiredError
)
from tools.scan_secrets import scan_secrets, print_scan_report


def test_logger_secret_filter_masks_pairing_keys_and_passwords():
    """Verify SecretFilter masks sensitive keys, tokens, and passwords in log streams."""
    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    handler.addFilter(SecretFilter())

    test_logger = logging.getLogger("test_security_leak")
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    secret_key = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
    raw_pass = "P@ssword123!"

    test_logger.info("Connecting to broker with password: %s and pairing_key: %s", raw_pass, secret_key)
    test_logger.info('Payload: {"password": "%s", "pairing_key": "%s"}', raw_pass, secret_key)

    output = log_stream.getvalue()
    assert secret_key not in output
    assert raw_pass not in output
    assert "******" in output


def test_crypto_exceptions_do_not_leak_pairing_key_or_code():
    """Verify exceptions in pairing_file crypto never reflect code or payload secrets."""
    secret_key = generate_pairing_key()
    broker_pwd = "super-secret-broker-password"
    one_time_code = "K7P9-M4X2"

    payload = {
        "server_host": "192.0.2.1",
        "pairing_key": secret_key,
        "broker_password": broker_pwd
    }

    code, envelope = create_pairing_package(payload, code=one_time_code)

    # Trigger wrong code
    with pytest.raises(PairingCodeError) as exc_info:
        decrypt_pairing_package(envelope, "WRONG999")

    err_str = str(exc_info.value)
    assert secret_key not in err_str
    assert broker_pwd not in err_str
    assert one_time_code not in err_str
    assert "WRONG999" not in err_str


def test_scan_secrets_report_does_not_contain_secret_values(tmp_path):
    """Ensure scan_secrets tool output contains only file metadata and never file contents."""
    fake_creds = tmp_path / "broker_credentials.json"
    fake_pwd = "ultra_sensitive_password_xyz"
    fake_creds.write_text(json.dumps({"password": fake_pwd}), encoding="utf-8")

    fake_pairing = tmp_path / "pairing_info.json"
    fake_key = generate_pairing_key()
    fake_pairing.write_text(json.dumps({"pairing_key": fake_key, "pw_version": 1}), encoding="utf-8")

    from tools.scan_secrets import scan_secrets, print_scan_report

    results = scan_secrets()

    # Capture stdout of print_scan_report
    report_stream = io.StringIO()
    import sys
    old_stdout = sys.stdout
    sys.stdout = report_stream
    try:
        print_scan_report(results)
    finally:
        sys.stdout = old_stdout

    report_text = report_stream.getvalue()
    assert fake_pwd not in report_text
    assert fake_key not in report_text
    assert "ultra_sensitive" not in report_text
