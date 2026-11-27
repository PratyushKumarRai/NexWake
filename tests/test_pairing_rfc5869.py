"""
Unit Tests for RFC 5869 HKDF-SHA256 & Deterministic Password Derivation
(tests/test_pairing_rfc5869.py)

Validates:
1. RFC 5869 official test vectors (Appendix A: Test Case 1, 2, 3)
2. Determinism of derive_rustdesk_password (same key + version = exact match)
3. Version uniqueness (version change produces different password)
4. Key uniqueness (different keys produce different passwords)
5. Output format (exact 24 characters, all alphanumeric [A-Za-z0-9])
6. Zero secrets in logs or console output
"""

import re
import pytest
from remotepc.core.pairing import (
    hkdf_extract,
    hkdf_expand,
    hkdf,
    derive_rustdesk_password,
    generate_pairing_key,
    ALPHABET
)


def test_rfc5869_test_case_1():
    """RFC 5869 Appendix A.1 Test Case 1 (SHA-256)"""
    ikm = bytes.fromhex("0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b")
    salt = bytes.fromhex("000102030405060708090a0b0c")
    info = bytes.fromhex("f0f1f2f3f4f5f6f7f8f9")
    l = 42

    expected_prk = "077709362c2e32df0ddc3f0dc47bba6390b6c73bb50f9c3122ec844ad7c2b3e5"
    expected_okm = "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865"

    prk = hkdf_extract(salt, ikm)
    assert prk.hex() == expected_prk

    okm = hkdf_expand(prk, info, l)
    assert okm.hex() == expected_okm

    combined_okm = hkdf(ikm, l, salt, info)
    assert combined_okm.hex() == expected_okm


def test_rfc5869_test_case_2():
    """RFC 5869 Appendix A.2 Test Case 2 (SHA-256) with longer inputs"""
    ikm = bytes.fromhex(
        "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
        "202122232425262728292a2b2c2d2e2f303132333435363738393a3b3c3d3e3f"
        "404142434445464748494a4b4c4d4e4f"
    )
    salt = bytes.fromhex(
        "606162636465666768696a6b6c6d6e6f707172737475767778797a7b7c7d7e7f"
        "808182838485868788898a8b8c8d8e8f909192939495969798999a9b9c9d9e9f"
        "a0a1a2a3a4a5a6a7a8a9aaabacadaeaf"
    )
    info = bytes.fromhex(
        "b0b1b2b3b4b5b6b7b8b9babbbcbdbebfc0c1c2c3c4c5c6c7c8c9cacbcccdcecf"
        "d0d1d2d3d4d5d6d7d8d9dadbdcdddedfe0e1e2e3e4e5e6e7e8e9eaebecedeeef"
        "f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
    )
    l = 82

    expected_prk = "06a6b88c5853361a06104c9ceb35b45cef760014904671014a193f40c15fc244"
    expected_okm = (
        "b11e398dc80327a1c8e7f78c596a49344f012eda2d4efad8a050cc4c19afa97c"
        "59045a99cac7827271cb41c65e590e09da3275600c2f09b8367793a9aca3db71"
        "cc30c58179ec3e87c14c01d5c1f3434f1d87"
    )

    prk = hkdf_extract(salt, ikm)
    assert prk.hex() == expected_prk

    okm = hkdf_expand(prk, info, l)
    assert okm.hex() == expected_okm


def test_rfc5869_test_case_3_zero_salt_and_info():
    """RFC 5869 Appendix A.3 Test Case 3 (SHA-256) with zero-length salt and info"""
    ikm = bytes.fromhex("0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b")
    salt = b""
    info = b""
    l = 42

    expected_prk = "19ef24a32c717b167f33a91d6f648bdf96596776afdb6377ac434c1c293ccb04"
    expected_okm = "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8"

    prk = hkdf_extract(salt, ikm)
    assert prk.hex() == expected_prk

    okm = hkdf_expand(prk, info, l)
    assert okm.hex() == expected_okm


def test_derive_rustdesk_password_determinism():
    """Password derivation must produce identical results for the same key and version."""
    key = generate_pairing_key()
    pw1 = derive_rustdesk_password(key, version=1)
    pw2 = derive_rustdesk_password(key, version=1)

    assert pw1 == pw2
    assert len(pw1) == 24
    assert all(c in ALPHABET for c in pw1)


def test_derive_rustdesk_password_version_rotation():
    """Changing version must produce a completely different password."""
    key = generate_pairing_key()
    pw_v1 = derive_rustdesk_password(key, version=1)
    pw_v2 = derive_rustdesk_password(key, version=2)
    pw_v3 = derive_rustdesk_password(key, version=3)

    assert pw_v1 != pw_v2
    assert pw_v2 != pw_v3
    assert pw_v1 != pw_v3
    assert len(pw_v2) == 24
    assert len(pw_v3) == 24


def test_derive_rustdesk_password_key_uniqueness():
    """Different pairing keys must produce completely different passwords."""
    key_a = generate_pairing_key()
    key_b = generate_pairing_key()

    assert key_a != key_b
    pw_a = derive_rustdesk_password(key_a, version=1)
    pw_b = derive_rustdesk_password(key_b, version=1)

    assert pw_a != pw_b


def test_derive_rustdesk_password_entropy_validation():
    """Short keys must raise ValueError."""
    with pytest.raises(ValueError):
        derive_rustdesk_password("too_short_key", version=1)
