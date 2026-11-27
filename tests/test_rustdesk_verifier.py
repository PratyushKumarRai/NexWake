"""
Unit tests for remotepc/core/rustdesk_verifier.py
Validates SHA-256 verification, Authenticode signature check, user prompt handling,
and immediate deletion of corrupt/tampered downloads.
"""

import hashlib
from pathlib import Path
from unittest.mock import patch, MagicMock

from remotepc.core.rustdesk_verifier import (
    verify_sha256,
    verify_authenticode_signature,
    offer_and_install_rustdesk,
    fetch_latest_release_info
)

def test_verify_sha256_match(tmp_path):
    test_file = tmp_path / "test.bin"
    content = b"hello secure world"
    test_file.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()

    ok, actual = verify_sha256(test_file, expected)
    assert ok is True
    assert actual == expected

def test_verify_sha256_mismatch(tmp_path):
    test_file = tmp_path / "test.bin"
    test_file.write_bytes(b"tampered content")

    ok, actual = verify_sha256(test_file, "0000000000000000000000000000000000000000000000000000000000000000")
    assert ok is False

def test_authenticode_signature_real_file():
    real_file = Path("laptop/rustdesk.exe")
    if real_file.exists():
        ok, status, signer = verify_authenticode_signature(real_file)
        assert ok is True
        assert status.lower() == "valid"
        assert "PURSLANE" in signer

def test_offer_and_install_user_declines(tmp_path):
    dest = tmp_path / "rustdesk.exe"
    mock_info = {
        "version": "1.5.3",
        "filename": "rustdesk-1.5.3-x86_64.exe",
        "url": "https://example.com/rustdesk.exe",
        "sha256": "abcdef",
        "size": 1000
    }

    with patch("remotepc.core.rustdesk_verifier.fetch_latest_release_info", return_value=mock_info):
        ok, msg = offer_and_install_rustdesk(dest, prompt_callback=lambda info: False)
        assert ok is False
        assert "declined" in msg
        assert not dest.exists()

def test_offer_and_install_hash_failure(tmp_path):
    dest = tmp_path / "rustdesk.exe"
    mock_info = {
        "version": "1.5.3",
        "filename": "rustdesk-1.5.3-x86_64.exe",
        "url": "https://example.com/rustdesk.exe",
        "sha256": "expected_good_hash",
        "size": 10
    }

    mock_resp = MagicMock()
    mock_resp.read.side_effect = [b"bad_content", b""]
    mock_resp.headers = {"Content-Length": "11"}
    mock_resp.__enter__.return_value = mock_resp

    with patch("remotepc.core.rustdesk_verifier.fetch_latest_release_info", return_value=mock_info), \
         patch("urllib.request.urlopen", return_value=mock_resp):
        ok, msg = offer_and_install_rustdesk(dest, prompt_callback=lambda info: True)
        assert ok is False
        assert "SHA-256 verification failed" in msg
        assert not dest.exists()
        assert not dest.with_suffix(".download.tmp").exists()
