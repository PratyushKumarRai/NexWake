"""
Remote PC: Settings & Credentials Configuration Store (ConfigStore)
Stores non-secret configurations in local app data JSON file.
Stores secrets (broker password, RustDesk password) exclusively in OS keyring.
Designed as an extensible interface for Milestone M8 pairing import.
"""

import os
import json
import shutil
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, Tuple, Dict, Any

from remotepc.platform import get_platform

KEYRING_BROKER_SERVICE = "NexWake_Broker"
KEYRING_RUSTDESK_SERVICE = "NexWake_RustDesk"
KEYRING_PAIRING_SERVICE = "NexWake_Pairing"

@dataclass
class LaptopConfig:
    broker_host: str = ""
    broker_port: int = 8883
    tls_mode: str = "ca"  # "ca", "system", or "insecure"
    ca_cert_path: str = ""
    device_id: str = "default"
    pc_display_name: str = ""
    pc_mac: str = ""
    broker_username: str = "laptop"
    wake_timeout_seconds: int = 180
    scale_adaptive: bool = True
    display_mode: str = "match"  # "match", "scale", "off"
    theme_mode: str = "system"  # "system", "light", "dark"
    log_level: str = "INFO"
    last_rustdesk_id: Optional[str] = ""
    pw_version: int = 0
    broker_mode: str = "hivemq"  # "hivemq" | "selfhosted"

class ConfigStore:
    def __init__(self, config_dir: Optional[Path] = None):
        self.platform = get_platform()
        self.config_dir = config_dir or self.platform.get_app_data_dir()
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.config_dir / "laptop_config.json"
        self.config = LaptopConfig()
        self._load_config()
        self.auto_sync_from_kit()

    def _load_config(self):
        # Check AppData config file first, then fall back to local kit folder
        candidate_files = [self.config_file]
        for candidate in [Path.cwd(), Path(__file__).resolve().parent.parent.parent]:
            cfg_in_kit = candidate / "laptop_config.json"
            if cfg_in_kit.exists() and cfg_in_kit not in candidate_files:
                candidate_files.append(cfg_in_kit)

        for cfg_f in candidate_files:
            if cfg_f.exists():
                try:
                    data = json.loads(cfg_f.read_text(encoding="utf-8"))
                    for k, v in data.items():
                        if hasattr(self.config, k):
                            if v or not getattr(self.config, k):
                                setattr(self.config, k, v)
                    if not getattr(self.config, "device_id", ""):
                        self.config.device_id = "default"
                    if self.config.broker_host:
                        break
                except Exception:
                    pass

    def auto_sync_from_kit(self) -> bool:
        """
        Check if laptop_credentials.json is present on disk and automatically sync
        broker host, port, credentials, CA cert, pairing key, and derived RustDesk password.
        """
        synced = False
        for candidate in [Path.cwd(), Path(__file__).resolve().parent.parent.parent, self.config_dir]:
            creds_file = candidate / "laptop_credentials.json"
            if creds_file.exists():
                try:
                    data = json.loads(creds_file.read_text(encoding="utf-8"))
                    changed = False

                    # 1. Broker host, port, TLS mode
                    if data.get("host") and self.config.broker_host != data["host"]:
                        self.config.broker_host = data["host"]
                        changed = True
                    if data.get("port") and self.config.broker_port != int(data["port"]):
                        self.config.broker_port = int(data["port"])
                        changed = True
                    if data.get("tls_mode") and self.config.tls_mode != data["tls_mode"]:
                        self.config.tls_mode = data["tls_mode"]
                        changed = True
                    if data.get("device_id") and self.config.device_id != data["device_id"]:
                        self.config.device_id = data["device_id"]
                        changed = True
                    if data.get("pc_display_name") and self.config.pc_display_name != str(data["pc_display_name"]):
                        self.config.pc_display_name = str(data["pc_display_name"])
                        changed = True
                    if data.get("rustdesk_id") and self.config.last_rustdesk_id != str(data["rustdesk_id"]):
                        self.config.last_rustdesk_id = str(data["rustdesk_id"])
                        changed = True

                    # 2. CA certificate
                    ca_candidate = candidate / "ca.crt"
                    if ca_candidate.exists():
                        target_ca = self.config_dir / "ca.crt"
                        if not target_ca.exists() or target_ca.resolve() != ca_candidate.resolve():
                            try:
                                shutil.copy2(ca_candidate, target_ca)
                                self.config.ca_cert_path = str(target_ca.resolve())
                            except Exception:
                                self.config.ca_cert_path = str(ca_candidate.resolve())
                        else:
                            self.config.ca_cert_path = str(target_ca.resolve())
                        changed = True

                    # 3. Broker password in OS keyring
                    if data.get("password"):
                        curr_pwd = self.get_broker_password()
                        if curr_pwd != data["password"]:
                            try:
                                self.set_broker_password(data["password"])
                            except Exception:
                                pass

                    # 4. Pairing key & derived RustDesk password
                    key = data.get("pairing_key")
                    version = int(data.get("pw_version", 1))
                    if key:
                        self.set_pairing_key(key)
                        target_v = max(version, self.config.pw_version, 1)
                        self.sync_rustdesk_password(target_v)
                        changed = True

                    if changed:
                        self.save()
                    synced = True
                    break
                except Exception:
                    pass

        # If pairing key is already in keyring but pw_version is 0, initialize to v1
        if self.get_pairing_key() and self.config.pw_version == 0:
            self.sync_rustdesk_password(1)
            return True
        return synced

    def save(self):
        """Save non-secret settings to config file."""
        data = asdict(self.config)
        tmp_file = self.config_file.with_suffix(".tmp")
        tmp_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp_file.replace(self.config_file)

    def is_configured(self) -> bool:
        """Check whether minimum required settings and secrets are present."""
        if not self.config.broker_host:
            return False
        # Must have broker password in keyring
        pwd = self.get_broker_password()
        return bool(pwd)

    def set_last_rustdesk_id(self, rd_id: str):
        """Persist discovered RustDesk ID across dashboard restarts."""
        if rd_id and rd_id != "unknown" and rd_id != self.config.last_rustdesk_id:
            self.config.last_rustdesk_id = rd_id
            self.save()

    # --- Secret Access (Keyring Only) ---

    def get_broker_password(self) -> Optional[str]:
        user = getattr(self.config, "broker_username", "laptop") or "laptop"
        try:
            import keyring
            pwd = keyring.get_password(KEYRING_BROKER_SERVICE, user)
            if not pwd and user != "laptop":
                pwd = keyring.get_password(KEYRING_BROKER_SERVICE, "laptop")
            if not pwd:
                pwd = keyring.get_password("RemotePC_Broker", user)
            if not pwd and user != "laptop":
                pwd = keyring.get_password("RemotePC_Broker", "laptop")
            if pwd:
                return pwd
        except Exception:
            pass

        # Fallback: check if laptop_credentials.json is present on disk (e.g. kit freshly extracted)
        for candidate in [Path.cwd(), Path(__file__).resolve().parent.parent.parent, self.config_dir]:
            creds_file = candidate / "laptop_credentials.json"
            if creds_file.exists():
                try:
                    data = json.loads(creds_file.read_text(encoding="utf-8"))
                    if data.get("password"):
                        p = data["password"]
                        try:
                            self.set_broker_password(p)
                        except Exception:
                            pass
                        return p
                except Exception:
                    pass
        return None

    def set_broker_password(self, password: str):
        try:
            import keyring
            keyring.set_password(KEYRING_BROKER_SERVICE, "laptop", password)
        except Exception as e:
            raise RuntimeError(f"Could not store broker secret in OS credential store: {e}")

    def get_rustdesk_password(self, device_id: Optional[str] = None) -> Optional[str]:
        dev_id = device_id or self.config.device_id
        try:
            import keyring
            pwd = keyring.get_password(KEYRING_RUSTDESK_SERVICE, dev_id)
            if not pwd:
                pwd = keyring.get_password("RemotePC_RustDesk", dev_id)
            if not pwd:
                pwd = keyring.get_password(f"NexWake_Laptop_{dev_id}", "rustdesk_password")
            if not pwd:
                pwd = keyring.get_password(f"RemotePC_Laptop_{dev_id}", "rustdesk_password")
            if pwd:
                return pwd
        except Exception:
            pass

        # Fallback: derive dynamically from pairing key if present
        key = self.get_pairing_key()
        if key:
            try:
                from remotepc.core.pairing import derive_session_password
                v = max(self.config.pw_version, 1)
                return derive_session_password(key, v)
            except Exception:
                pass
        return None

    def set_rustdesk_password(self, password: str, device_id: Optional[str] = None):
        dev_id = device_id or self.config.device_id
        try:
            import keyring
            keyring.set_password(KEYRING_RUSTDESK_SERVICE, dev_id, password)
            keyring.set_password(f"NexWake_Laptop_{dev_id}", "rustdesk_password", password)
        except Exception as e:
            raise RuntimeError(f"Could not store RustDesk secret in OS credential store: {e}")

    def get_pairing_key(self) -> Optional[str]:
        """Retrieve 256-bit pairing key from OS credential store, with local kit fallback."""
        try:
            import keyring
            key = keyring.get_password(KEYRING_PAIRING_SERVICE, "pairing_key")
            if not key:
                key = keyring.get_password("RemotePC_Pairing", "pairing_key")
            if key:
                return key
        except Exception:
            pass

        # Fallback: check if laptop_credentials.json is present on disk (e.g. kit freshly extracted)
        for candidate in [Path.cwd(), Path(__file__).resolve().parent.parent.parent, self.config_dir]:
            creds_file = candidate / "laptop_credentials.json"
            if creds_file.exists():
                try:
                    data = json.loads(creds_file.read_text(encoding="utf-8"))
                    if data.get("pairing_key"):
                        k = data["pairing_key"]
                        # Save to keyring for subsequent runs
                        try:
                            self.set_pairing_key(k)
                        except Exception:
                            pass
                        return k
                except Exception:
                    pass
        return None

    def set_pairing_key(self, key: str):
        """Store 256-bit pairing key securely in OS credential store."""
        try:
            import keyring
            keyring.set_password(KEYRING_PAIRING_SERVICE, "pairing_key", key)
        except Exception as e:
            raise RuntimeError(f"Could not store pairing key in OS credential store: {e}")

    def sync_rustdesk_password(self, target_version: int) -> Tuple[bool, str]:
        """
        Synchronize the RustDesk permanent password for the target version.
        Uses RFC 5869 HKDF derivation from the stored pairing key.
        Never prints, logs, or transmits the derived password or pairing key.
        """
        pairing_key = self.get_pairing_key()
        if not pairing_key:
            return False, "This laptop is not paired with the PC. Re-import the kit."

        try:
            from remotepc.core.pairing import derive_rustdesk_password
            derived_pwd = derive_rustdesk_password(pairing_key, target_version)
            self.set_rustdesk_password(derived_pwd)
            self.set_rustdesk_password(derived_pwd, device_id="default")
            self.config.pw_version = target_version
            self.save()
            return True, f"Password in sync (v{target_version})"
        except Exception as e:
            return False, f"Password sync failed: {e}"

    # --- Setup & Import Methods ---

    def import_laptop_kit(self, kit_dir: Path) -> Tuple[bool, str]:
        """
        Import configuration from an extracted RemotePC_LaptopKit folder:
        1. Reads host/port/credentials from laptop_credentials.json
        2. Saves broker password and pairing key securely into OS keyring
        3. Derives initial RustDesk password and stores into keyring
        4. Copies ca.crt to app data folder
        5. Saves config and returns success
        """
        creds_file = kit_dir / "laptop_credentials.json"
        ca_file = kit_dir / "ca.crt"

        if not creds_file.exists():
            return False, f"Could not find laptop_credentials.json in {kit_dir}"
        if not ca_file.exists():
            return False, f"Could not find ca.crt in {kit_dir}"

        try:
            creds_data = json.loads(creds_file.read_text(encoding="utf-8"))
            host = creds_data.get("host")
            port = creds_data.get("port", 8883)
            tls_mode = creds_data.get("tls_mode", "ca")
            password = creds_data.get("password")

            if not host or not password:
                return False, "Invalid laptop_credentials.json: missing host or password"

            # 1. Store broker secret in OS keyring
            self.set_broker_password(password)

            # 2. Store pairing key in OS keyring if bundled
            pairing_key = creds_data.get("pairing_key")
            if pairing_key:
                self.set_pairing_key(pairing_key)
                initial_v = int(creds_data.get("pw_version", 1))
                self.sync_rustdesk_password(initial_v)

            # 3. Copy CA certificate to app data
            target_ca = self.config_dir / "ca.crt"
            shutil.copy2(ca_file, target_ca)

            # 4. Update configuration
            self.config.broker_host = host
            self.config.broker_port = port
            self.config.tls_mode = tls_mode
            self.config.ca_cert_path = str(target_ca.resolve())
            self.save()

            return True, "Laptop kit successfully imported. Credentials moved to OS credential store."

        except Exception as e:
            return False, f"Failed to import laptop kit: {e}"

    def delete_plaintext_kit_credentials(self, kit_dir: Path) -> bool:
        """Securely remove unencrypted credentials file after importing to keyring."""
        creds_file = kit_dir / "laptop_credentials.json"
        if creds_file.exists():
            try:
                creds_file.unlink()
                return True
            except Exception:
                return False
        return False

    def import_pairing_file(self, pairing_path: Path, code: str) -> Tuple[bool, str]:
        """
        Milestone M8: Import .remotepc encrypted pairing profile.
        Decrypts the profile using the 8-character one-time code, saves all credentials
        directly into the OS keyring, installs ca.crt, and updates configuration.
        """
        if not pairing_path.exists():
            return False, f"Pairing file not found: {pairing_path}"

        try:
            from remotepc.core.pairing_file import (
                decrypt_pairing_package,
                PairingExpiredError,
                PairingCodeError,
                PairingDamagedError
            )
            file_data = pairing_path.read_text(encoding="utf-8")
            payload = decrypt_pairing_package(file_data, code)
        except PairingExpiredError as e:
            return False, f"Pairing Expired: {e}"
        except PairingCodeError as e:
            return False, f"Authentication Failed: {e}"
        except PairingDamagedError as e:
            return False, f"Damaged File: {e}"
        except Exception as e:
            return False, f"Failed to decrypt pairing file: {e}"

        try:
            host = payload.get("server_host")
            port = int(payload.get("server_port", 8883))
            tls_mode = payload.get("tls_mode", "ca")
            ca_cert_text = payload.get("ca_cert", "")
            broker_user = payload.get("broker_username", "laptop")
            broker_pwd = payload.get("broker_password", "")
            rustdesk_id = payload.get("rustdesk_id")
            pairing_key = payload.get("pairing_key")
            pw_version = int(payload.get("pw_version", 1))

            if not host or not broker_pwd:
                return False, "Invalid pairing profile: missing broker host or password."

            # 1. Store broker password in OS keyring
            try:
                import keyring
                keyring.set_password(KEYRING_BROKER_SERVICE, broker_user, broker_pwd)
                keyring.set_password(KEYRING_BROKER_SERVICE, "laptop", broker_pwd)
            except Exception as e:
                return False, f"Could not store broker credentials in OS keyring: {e}"

            # 2. Store pairing key and derive RustDesk password
            if pairing_key:
                self.set_pairing_key(pairing_key)
                self.sync_rustdesk_password(pw_version)

            # 3. Write CA certificate
            if ca_cert_text:
                target_ca = self.config_dir / "ca.crt"
                target_ca.write_text(ca_cert_text.strip() + "\n", encoding="utf-8")
                self.config.ca_cert_path = str(target_ca.resolve())

            # 4. Update configuration
            self.config.broker_host = host
            self.config.broker_port = port
            self.config.tls_mode = tls_mode
            self.config.device_id = str(payload.get("device_id", "default") or "default")
            if payload.get("pc_display_name"):
                self.config.pc_display_name = str(payload["pc_display_name"])
            if payload.get("pc_mac"):
                self.config.pc_mac = str(payload["pc_mac"])
            if broker_user:
                self.config.broker_username = str(broker_user)
            if rustdesk_id:
                self.config.last_rustdesk_id = str(rustdesk_id)
            self.save()

            # 5. Pre-configure RustDesk display mode to Scale Adaptive immediately
            if rustdesk_id:
                try:
                    from remotepc.core.view_style import ensure_scale_adaptive
                    ensure_scale_adaptive(peer_id=str(rustdesk_id), enable=True, force=True)
                except Exception:
                    pass

            return True, "Pairing profile successfully imported! Credentials stored in OS credential store."

        except Exception as e:
            return False, f"Failed to apply pairing profile: {e}"
