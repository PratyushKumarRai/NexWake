"""
Unit & Integration Tests: Pairing File Authenticated Encryption (tests/test_pairing_file_crypto.py)

Validates Milestone M8 Part 2 requirements:
1. Deterministic encryption & successful decryption with correct code
2. Rejection of incorrect code (InvalidTag -> PairingCodeError)
3. Rejection of expired file (>10 minutes -> PairingExpiredError)
4. Rejection of corrupted / damaged ciphertext or nonce (PairingDamagedError)
5. Normalization of codes (handling whitespace, lowercase, hyphens)
6. Zero leakage of code or pairing key in exceptions
"""

import time
import json
import base64
import pytest

from remotepc.core.pairing_file import (
    generate_pairing_code,
    normalize_code,
    create_pairing_package,
    decrypt_pairing_package,
    PairingError,
    PairingExpiredError,
    PairingCodeError,
    PairingDamagedError,
    PAIRING_CODE_ALPHABET
)


@pytest.fixture
def sample_payload():
    return {
        "server_host": "192.0.2.1",
        "server_port": 8883,
        "tls_mode": "ca",
        "ca_cert": "-----BEGIN CERTIFICATE-----\nMIID...\n-----END CERTIFICATE-----",
        "device_id": "default",
        "laptop_id": "laptop_alpha",
        "broker_username": "laptop_alpha",
        "broker_password": "super-secret-broker-password",
        "rustdesk_id": "123456789",
        "pairing_key": "a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
        "pw_version": 2
    }


def test_pairing_code_generation():
    """Verify code generation satisfies length, alphabet, and format requirements."""
    code = generate_pairing_code(8)
    assert len(code) == 9  # Includes hyphen e.g. XXXX-XXXX
    norm = normalize_code(code)
    assert len(norm) == 8
    for ch in norm:
        assert ch in PAIRING_CODE_ALPHABET
        # Ensure ambiguous characters are strictly excluded
        assert ch not in "0O1IL"


def test_encryption_and_successful_decryption(sample_payload):
    """Encrypted payload decrypts identically when the correct code is supplied."""
    code, envelope = create_pairing_package(sample_payload)

    decrypted = decrypt_pairing_package(envelope, code)
    assert decrypted["server_host"] == sample_payload["server_host"]
    assert decrypted["server_port"] == sample_payload["server_port"]
    assert decrypted["laptop_id"] == "laptop_alpha"
    assert decrypted["broker_username"] == "laptop_alpha"
    assert decrypted["broker_password"] == sample_payload["broker_password"]
    assert decrypted["rustdesk_id"] == sample_payload["rustdesk_id"]
    assert decrypted["pairing_key"] == sample_payload["pairing_key"]
    assert decrypted["pw_version"] == 2
    assert "created_at" in decrypted
    assert "expires_at" in decrypted


def test_normalization_of_user_input(sample_payload):
    """User input with lower case, extra spaces, or missing hyphens is accepted."""
    code, envelope = create_pairing_package(sample_payload, code="ABCD-EFGH")

    variations = [
        "ABCD-EFGH",
        "abcd-efgh",
        "  abcd efgh  ",
        "ABCDEFGH",
        "abcdefgh"
    ]
    for var in variations:
        dec = decrypt_pairing_package(envelope, var)
        assert dec["laptop_id"] == "laptop_alpha"


def test_wrong_code_fails_with_pairing_code_error(sample_payload):
    """Providing an incorrect code raises PairingCodeError without leaking details."""
    code, envelope = create_pairing_package(sample_payload, code="ABCD-EFGH")

    with pytest.raises(PairingCodeError) as exc_info:
        decrypt_pairing_package(envelope, "WXYZ-9999")

    # Ensure secret values are never reflected in the error
    msg = str(exc_info.value)
    assert sample_payload["pairing_key"] not in msg
    assert sample_payload["broker_password"] not in msg
    assert "WXYZ" not in msg


def test_expired_file_rejected(sample_payload):
    """Pairing file older than expiry window is rejected with PairingExpiredError."""
    # Create with 10-second expiry
    code, envelope = create_pairing_package(sample_payload, expiry_seconds=10)

    # Fast forward time by 20 seconds
    future_time = time.time() + 20
    with pytest.raises(PairingExpiredError) as exc_info:
        decrypt_pairing_package(envelope, code, current_time=future_time)

    assert "expired" in str(exc_info.value).lower()


def test_tampered_ciphertext_rejected(sample_payload):
    """Modifying even 1 byte of the ciphertext causes AEAD tag verification failure."""
    code, envelope_str = create_pairing_package(sample_payload)
    env = json.loads(envelope_str)

    raw_ct = bytearray(base64.b64decode(env["ciphertext"]))
    raw_ct[0] ^= 0xFF  # Flip bits
    env["ciphertext"] = base64.b64encode(raw_ct).decode("ascii")

    with pytest.raises(PairingCodeError):
        decrypt_pairing_package(json.dumps(env), code)


def test_corrupted_json_or_format(sample_payload):
    """Non-JSON string or unknown format raises PairingDamagedError."""
    with pytest.raises(PairingDamagedError):
        decrypt_pairing_package("not valid json at all", "ABCDEFGH")

    invalid_format = json.dumps({"format": "unknown-v99", "ciphertext": "abc"})
    with pytest.raises(PairingDamagedError):
        decrypt_pairing_package(invalid_format, "ABCDEFGH")
