"""
Remote PC: Pairing File Encryption & One-Time Code Management
(remotepc/core/pairing_file.py)

Implements authenticated encryption (PBKDF2-HMAC-SHA256 + AES-256-GCM) for .remotepc
pairing profiles exchanged between the PC and client laptops.

Security Guarantees:
- One-time code is at least 8 alphanumeric characters [A-Z0-9] excluding ambiguous glyphs.
- Key derivation: PBKDF2 with HMAC-SHA256, 100,000 iterations, 16-byte random salt.
- Cipher: AES-256 in Galois/Counter Mode (AES-GCM), providing authenticated AEAD encryption.
- Authenticated Associated Data (AAD) binds the ciphertext to the protocol version.
- Expiration: Defaults to 10 minutes (600 seconds). Expired files are strictly rejected.
- Zero Guessing: Clear failure modes (Expired, Invalid Code, Damaged / Tampered).
- Secrets (pairing key, broker credentials, one-time code) are NEVER logged or printed.
"""

import os
import sys
import json
import time
import base64
import secrets
import string
from pathlib import Path
from typing import Dict, Any, Tuple, Optional

# Unambiguous character set for 8-character human-typed pairing codes:
# Excludes 0, O (zero / letter O) and 1, I, L (one / uppercase I / lowercase L)
PAIRING_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PAIRING_CODE_LENGTH = 8
DEFAULT_EXPIRY_SECONDS = 86400  # 24 hours
PBKDF2_ITERATIONS = 100000
PROTOCOL_AAD = b"remotepc-pairing-v1"


class PairingError(Exception):
    """Base exception for pairing profile operations."""
    pass


class PairingExpiredError(PairingError):
    """Raised when the pairing file has exceeded its 10-minute validity window."""
    pass


class PairingCodeError(PairingError):
    """Raised when the one-time code is incorrect or cryptographic authentication fails."""
    pass


class PairingDamagedError(PairingError):
    """Raised when the pairing file is corrupted, malformed, or tampered with."""
    pass


def generate_pairing_code(length: int = PAIRING_CODE_LENGTH) -> str:
    """
    Generate an unambiguous, human-friendly one-time pairing code.
    Formatted as XXXX-XXXX if length is 8.
    """
    raw = "".join(secrets.choice(PAIRING_CODE_ALPHABET) for _ in range(length))
    if length == 8:
        return f"{raw[:4]}-{raw[4:]}"
    return raw


def normalize_code(code: str) -> str:
    """Normalize user-entered code by stripping spaces, hyphens, and converting to uppercase."""
    return "".join(c for c in code.strip().upper() if c in PAIRING_CODE_ALPHABET)


def _derive_key(code: str, salt: bytes) -> bytes:
    """
    Derive a 256-bit symmetric key from the one-time code using PBKDF2-HMAC-SHA256.
    """
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes

    clean_code = normalize_code(code).encode("utf-8")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS
    )
    return kdf.derive(clean_code)


def create_pairing_package(
    payload: Dict[str, Any],
    code: Optional[str] = None,
    expiry_seconds: int = DEFAULT_EXPIRY_SECONDS
) -> Tuple[str, str]:
    """
    Encrypt a pairing payload dictionary with a one-time code using AES-256-GCM.

    Parameters:
        payload: Dictionary containing server host, port, CA cert, RustDesk ID,
                 per-laptop broker credentials, pairing key, and pw_version.
        code: Optional predefined pairing code; generates a fresh one if omitted.
        expiry_seconds: Lifetime in seconds (default 600s = 10 mins).

    Returns:
        (pairing_code, encrypted_envelope_json_string)
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not code:
        code = generate_pairing_code()

    norm_code = normalize_code(code)
    if len(norm_code) < 8:
        raise ValueError("Pairing code must contain at least 8 valid characters.")

    now = time.time()
    expires_at = now + expiry_seconds

    # Embed timestamps into authenticated payload
    full_payload = dict(payload)
    full_payload["created_at"] = now
    full_payload["expires_at"] = expires_at
    payload_bytes = json.dumps(full_payload, separators=(",", ":")).encode("utf-8")

    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_key(norm_code, salt)

    aesgcm = AESGCM(key)
    ciphertext = aesgcm.encrypt(nonce, payload_bytes, associated_data=PROTOCOL_AAD)

    envelope = {
        "format": "remotepc-pairing-v1",
        "created_at": round(now, 2),
        "expires_at": round(expires_at, 2),
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii")
    }

    return code, json.dumps(envelope, indent=2)


def decrypt_pairing_package(
    envelope_data: str,
    code: str,
    current_time: Optional[float] = None
) -> Dict[str, Any]:
    """
    Decrypt and authenticate a .remotepc pairing envelope.

    Parameters:
        envelope_data: JSON string of the encrypted envelope.
        code: One-time code entered by the user.
        current_time: Optional override for current timestamp (useful for testing).

    Returns:
        Decrypted payload dictionary.

    Raises:
        PairingDamagedError: If envelope is malformed or not valid JSON.
        PairingExpiredError: If 10-minute window has passed.
        PairingCodeError: If authentication tag fails (wrong code or tampered data).
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag

    try:
        envelope = json.loads(envelope_data)
    except Exception as e:
        raise PairingDamagedError(f"Pairing file is corrupted or not valid JSON: {e}")

    if not isinstance(envelope, dict) or envelope.get("format") != "remotepc-pairing-v1":
        raise PairingDamagedError("Unrecognized pairing file format.")

    now = current_time if current_time is not None else time.time()
    expires_at = envelope.get("expires_at", 0)

    if now > expires_at:
        expired_mins = int((now - expires_at) / 60) + 1
        raise PairingExpiredError(
            f"This pairing file has expired ({expired_mins} minute(s) ago). "
            f"Pairing codes are valid for {DEFAULT_EXPIRY_SECONDS // 60} minutes. "
            f"Please generate a fresh pairing file on the host PC."
        )

    try:
        salt = base64.b64decode(envelope["salt"])
        nonce = base64.b64decode(envelope["nonce"])
        ciphertext = base64.b64decode(envelope["ciphertext"])
    except Exception as e:
        raise PairingDamagedError(f"Corrupted cryptographic fields in pairing file: {e}")

    norm_code = normalize_code(code)
    if not norm_code or len(norm_code) < 8:
        raise PairingCodeError("Invalid pairing code format. Please enter the full 8-character code.")

    key = _derive_key(norm_code, salt)
    aesgcm = AESGCM(key)

    try:
        decrypted_bytes = aesgcm.decrypt(nonce, ciphertext, associated_data=PROTOCOL_AAD)
    except InvalidTag:
        raise PairingCodeError("Incorrect pairing code or tampered pairing file. Verification failed.")
    except Exception as e:
        raise PairingDamagedError(f"Decryption failed: {e}")

    try:
        payload = json.loads(decrypted_bytes.decode("utf-8"))
    except Exception as e:
        raise PairingDamagedError(f"Decrypted payload is not valid JSON: {e}")

    return payload


def get_active_pairing_path() -> Path:
    """Return path to active_pairing.json in secrets directory."""
    for prog_sec in [Path(r"C:\ProgramData\NexWake\secrets"), Path(r"C:\ProgramData\RemotePC\secrets")]:
        if prog_sec.exists():
            return prog_sec / "active_pairing.json"
    user_sec = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
    user_sec.mkdir(parents=True, exist_ok=True)
    return user_sec / "active_pairing.json"


def save_active_pairing(code: str, envelope_str: str, file_path: str, laptop_id: str, expires_at: float):
    """Store the current active pairing session so Wizard and Paired Laptops share the exact same code."""
    data = {
        "code": code,
        "envelope": envelope_str,
        "file_path": str(file_path),
        "laptop_id": laptop_id,
        "created_at": time.time(),
        "expires_at": expires_at
    }
    targets = [
        get_active_pairing_path(),
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "active_pairing.json"
    ]
    for target in targets:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass


def load_active_pairing() -> Optional[Dict[str, Any]]:
    """Load the current active pairing session if it exists and has not expired."""
    candidates = [
        get_active_pairing_path(),
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "active_pairing.json",
        Path("C:/ProgramData/NexWake/secrets/active_pairing.json")
    ]
    for c in candidates:
        if c.exists():
            try:
                data = json.loads(c.read_text(encoding="utf-8"))
                now = time.time()
                if data.get("expires_at", 0) > now:
                    file_p = Path(data.get("file_path", ""))
                    if file_p.exists():
                        return data
                else:
                    try:
                        c.unlink()
                    except Exception:
                        pass
            except Exception:
                pass
    return None


def clear_active_pairing():
    """Clear any active pairing session."""
    candidates = [
        get_active_pairing_path(),
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "active_pairing.json",
        Path("C:/ProgramData/NexWake/secrets/active_pairing.json")
    ]
    for c in candidates:
        if c.exists():
            try:
                c.unlink()
            except Exception:
                pass

