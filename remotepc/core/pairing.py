"""
Remote PC: Pairing Key Management & RFC 5869 HKDF Password Derivation
(remotepc/core/pairing.py)

Implements RFC 5869 HKDF-SHA256 for deterministic, zero-network password synchronization
between the Host PC and the Client Laptop.

Security Guarantees:
- Secrets (pairing key, derived passwords) NEVER travel over MQTT.
- Only the integer version number (pw_version) is published in heartbeats.
- Derived passwords use uniform rejection sampling over [A-Za-z0-9] to eliminate modulo bias.
"""

import os
import sys
import json
import secrets
import hashlib
import hmac
import string
from pathlib import Path
from typing import Optional, Tuple, Dict, Any, Union

# Context info string for RustDesk password derivation
HKDF_CONTEXT_INFO = b"remotepc-rustdesk-permanent-pw"

# 62 alphanumeric characters [a-z, A-Z, 0-9]
ALPHABET = string.ascii_letters + string.digits  # len = 62
# Largest multiple of 62 less than 256 is 248 (62 * 4 = 248).
# Bytes in [0, 247] are uniformly distributed modulo 62.
MAX_UNBIASED_BYTE = 248

CANDIDATE_SECRET_DIRS = [
    Path(r"C:\ProgramData\NexWake\secrets"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets",
    Path(r"C:\ProgramData\RemotePC\secrets"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets",
    Path(__file__).resolve().parent.parent.parent / "secrets"
]


# =====================================================================
# RFC 5869 HKDF-SHA256 Implementation (Zero External Dependencies)
# =====================================================================

def hkdf_extract(salt: Optional[bytes], ikm: bytes, hash_mod=hashlib.sha256) -> bytes:
    """
    RFC 5869 Section 2.2: Extract
    PRK = HMAC-Hash(salt, ikm)
    If salt is not provided or empty, a string of HashLen zeros is used.
    """
    hash_len = hash_mod().digest_size
    if not salt:
        salt = b"\x00" * hash_len
    return hmac.new(salt, ikm, hash_mod).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int, hash_mod=hashlib.sha256) -> bytes:
    """
    RFC 5869 Section 2.3: Expand
    OKM = first L octets of T(1) | T(2) | ...
    T(0) = empty
    T(1) = HMAC-Hash(PRK, T(0) | info | 0x01)
    T(2) = HMAC-Hash(PRK, T(1) | info | 0x02)
    """
    hash_len = hash_mod().digest_size
    if length > 255 * hash_len:
        raise ValueError(f"Requested length {length} exceeds HKDF maximum {255 * hash_len}")

    n = (length + hash_len - 1) // hash_len
    okm = bytearray()
    t = b""
    for i in range(1, n + 1):
        t = hmac.new(prk, t + info + bytes([i]), hash_mod).digest()
        okm.extend(t)

    return bytes(okm[:length])


def hkdf(ikm: bytes, length: int, salt: Optional[bytes] = None, info: bytes = b"", hash_mod=hashlib.sha256) -> bytes:
    """RFC 5869 combined Extract-and-Expand."""
    prk = hkdf_extract(salt, ikm, hash_mod)
    return hkdf_expand(prk, info, length, hash_mod)


# =====================================================================
# Deterministic Password Derivation
# =====================================================================

def derive_rustdesk_password(
    pairing_key: Union[bytes, str],
    version: int,
    length: int = 24
) -> str:
    """
    Derive a strong 24-character alphanumeric RustDesk permanent password
    from a 256-bit pairing key and integer version using RFC 5869 HKDF-SHA256.

    Parameters:
        pairing_key: 32 raw bytes or 64 hex characters.
        version: Integer password generation version (>= 1).
        length: Number of alphanumeric characters (default 24).

    Returns:
        A deterministic 24-character string in [A-Za-z0-9].
    """
    if isinstance(pairing_key, str):
        # Hex encoded string or raw string
        try:
            ikm = bytes.fromhex(pairing_key.strip())
        except ValueError:
            ikm = pairing_key.strip().encode("utf-8")
    else:
        ikm = bytes(pairing_key)

    if len(ikm) < 16:
        raise ValueError("Pairing key must have at least 128 bits (16 bytes) of entropy")

    # Non-secret salt binds the derivation to the version
    salt = f"pw_version:{version}".encode("utf-8")
    info = HKDF_CONTEXT_INFO

    prk = hkdf_extract(salt, ikm, hashlib.sha256)

    # Use rejection sampling over bytes to eliminate modulo bias
    chars = []
    chunk_idx = 0
    while len(chars) < length:
        # Expand chunks of 64 bytes with chunk index if needed
        chunk_info = info + bytes([chunk_idx]) if chunk_idx > 0 else info
        raw_bytes = hkdf_expand(prk, chunk_info, 64, hashlib.sha256)
        for b in raw_bytes:
            if b < MAX_UNBIASED_BYTE:
                chars.append(ALPHABET[b % len(ALPHABET)])
                if len(chars) == length:
                    break
        chunk_idx += 1

    return "".join(chars)


def generate_pairing_key() -> str:
    """Generate a fresh cryptographically secure 256-bit pairing key as a 64-char hex string."""
    return secrets.token_hex(32)


# =====================================================================
# Protected Secrets Storage on PC
# =====================================================================

def get_pairing_file_path() -> Path:
    """Return the preferred writable path for pairing_info.json."""
    for progdata_sec in [Path(r"C:\ProgramData\NexWake\secrets"), Path(r"C:\ProgramData\RemotePC\secrets")]:
        if progdata_sec.exists():
            return progdata_sec / "pairing_info.json"

    for base in CANDIDATE_SECRET_DIRS:
        try:
            if base.exists():
                # Test write capability
                test_file = base / ".write_test"
                try:
                    test_file.touch()
                    test_file.unlink()
                    return base / "pairing_info.json"
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            continue

    # Default to ProgramData if available, else user appdata secrets directory
    user_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
    try:
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir / "pairing_info.json"
    except Exception:
        fallback = Path(__file__).resolve().parent.parent.parent / "secrets"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback / "pairing_info.json"


def load_pairing_info() -> Optional[Dict[str, Any]]:
    """
    Load pairing info (pairing_key, pw_version) from the protected secrets directory.
    Scans all candidate directories and returns the record with the highest pw_version.
    Returns None if no valid pairing file exists.
    """
    best_info = None
    highest_v = -1
    for base in CANDIDATE_SECRET_DIRS:
        try:
            target = base / "pairing_info.json"
            if target.exists():
                with open(target, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "pairing_key" in data and "pw_version" in data:
                        v = int(data["pw_version"])
                        if v > highest_v:
                            highest_v = v
                            best_info = data
        except (PermissionError, OSError):
            continue
        except Exception:
            pass
    return best_info


def save_pairing_info(pairing_key: str, pw_version: int) -> bool:
    """
    Save pairing info securely across accessible secrets directories.
    Sets restrictive NTFS permissions on Windows when possible.
    """
    data = {
        "pairing_key": pairing_key,
        "pw_version": int(pw_version)
    }
    saved_any = False

    for base in CANDIDATE_SECRET_DIRS:
        try:
            # Never recreate purged non-ProgramData directories
            if base not in [Path(r"C:\ProgramData\NexWake\secrets"), Path(r"C:\ProgramData\RemotePC\secrets")] and not base.exists():
                continue

            target = base / "pairing_info.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            # Try atomic write via temp file first; fallback to direct file write if directory creation is restricted
            temp_file = target.with_suffix(".tmp")
            try:
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                temp_file.replace(target)
            except (PermissionError, OSError):
                with open(target, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
            saved_any = True

            # If successfully saved to authoritative ProgramData secrets, no need to touch others
            if base in [Path(r"C:\ProgramData\NexWake\secrets"), Path(r"C:\ProgramData\RemotePC\secrets")]:
                break

            # Set restrictive permissions if on Windows
            if sys.platform == "win32":
                try:
                    from remotepc.core.process_utils import run_silent
                    user = os.environ.get("USERNAME", "")
                    grants = ["/grant:r", "SYSTEM:(F)", "/grant:r", "Administrators:(F)"]
                    if user:
                        grants.extend(["/grant:r", f"{user}:(F)"])
                    run_silent(
                        ["icacls", str(target), "/inheritance:r"] + grants,
                        capture_output=True, text=True, timeout=5
                    )
                except Exception:
                    pass
        except (PermissionError, OSError):
            continue
        except Exception:
            pass

    return saved_any


def get_or_create_pairing_info() -> Tuple[str, int]:
    """
    Retrieve existing pairing key and version, or generate a fresh key with version 1.
    """
    info = load_pairing_info()
    if info and info.get("pairing_key") and info.get("pw_version"):
        return info["pairing_key"], int(info["pw_version"])

    new_key = generate_pairing_key()
    new_version = 1
    save_pairing_info(new_key, new_version)
    return new_key, new_version
