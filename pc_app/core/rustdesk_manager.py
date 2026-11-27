"""
Remote PC: RustDesk Manager for PC App (pc_app/core/rustdesk_manager.py)
Detects RustDesk service, offers verified download with hash/signature check,
retrieves ID, and provides secure permanent password rotation (shown ONCE on screen).
"""

import sys
import subprocess
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

from remotepc.core.process_utils import run_silent, NO_WINDOW_FLAG

from tools.setup_rustdesk import (
    get_installed_service_exe,
    retrieve_rustdesk_id,
    generate_strong_password,
    set_permanent_password
)
from remotepc.core.pairing import (
    get_or_create_pairing_info,
    load_pairing_info,
    save_pairing_info,
    derive_rustdesk_password
)
from pc_agent.reporter import get_rustdesk_id
from tools.connect import download_rustdesk_client

class RustDeskManager:
    """Manages local RustDesk installation, verification, and credentials."""

    def __init__(self):
        self._cached_id: Optional[str] = None

    def find_executable(self) -> Optional[Path]:
        return get_installed_service_exe()

    def get_id(self, force_refresh: bool = False) -> str:
        if not force_refresh and self._cached_id and self._cached_id != "unknown":
            return self._cached_id

        exe = self.find_executable()
        if exe:
            rd_id = retrieve_rustdesk_id(exe)
            if rd_id and rd_id != "unknown":
                self._cached_id = rd_id
                return rd_id
        fallback_id = get_rustdesk_id()
        if fallback_id and fallback_id != "unknown":
            self._cached_id = fallback_id
            return fallback_id
        return fallback_id

    def is_service_installed(self) -> bool:
        """Check if RustDesk service exists and is running."""
        if sys.platform != "win32":
            return False
        cmd = ["sc.exe", "query", "RustDesk"]
        try:
            res = run_silent(cmd, capture_output=True, text=True, timeout=5)
            return "RUNNING" in res.stdout.upper()
        except Exception:
            return False

    def install_and_start_service(self) -> Tuple[bool, str]:
        """Install and start RustDesk Windows service, triggering elevation if needed."""
        exe = self.find_executable()
        if not exe:
            return False, "RustDesk executable not found in Program Files."

        from tools.setup_rustdesk import install_rustdesk_service, is_admin
        if is_admin():
            ok = install_rustdesk_service(exe)
            if ok:
                pwd, ver = self.get_current_password()
                if pwd:
                    set_permanent_password(exe, pwd)
                return True, "RustDesk service installed and running successfully."
            return False, "Failed to register or start RustDesk Windows service."
        else:
            # Trigger elevated fix_all_services
            workspace = Path(__file__).resolve().parent.parent.parent
            cmd = (
                f"Start-Process powershell -Verb RunAs -ArgumentList "
                f"'-NoExit', '-Command', 'cd ''{workspace}''; .\\.venv\\Scripts\\python tools/fix_all_services.py'"
            )
            run_silent(["powershell.exe", "-NoProfile", "-Command", cmd])
            return True, "Elevation requested. Confirm Windows UAC prompt to start service."

    def download_and_verify(self, target_dir: Optional[Path] = None) -> Tuple[bool, str, Optional[Path]]:
        """
        Offer verified download of RustDesk client.
        Checks official SHA-256 and Authenticode digital signature.
        """
        dest_dir = target_dir or (Path.home() / "Downloads")
        downloaded = download_rustdesk_client(dest_dir)
        if downloaded and downloaded.exists():
            return True, "RustDesk downloaded and verified successfully (SHA-256 & Authenticode signature valid).", downloaded
        return False, "RustDesk download or cryptographic signature verification failed.", None

    def get_pw_version(self) -> int:
        """Return current password version, or 1 if not initialized."""
        info = load_pairing_info()
        if info and "pw_version" in info:
            return int(info["pw_version"])
        return 1

    def get_current_password(self) -> Tuple[Optional[str], int]:
        """
        Retrieve derived permanent password for the current version.
        Used strictly for the on-screen 'Show password for other devices' action.
        """
        key, version = get_or_create_pairing_info()
        pwd = derive_rustdesk_password(key, version)
        return pwd, version

    def rotate_password(self) -> Tuple[bool, str, str, int]:
        """
        Derive and apply the next version of the permanent password.
        Increments pw_version, stores in protected secrets, and updates RustDesk.
        Returns (success, message, new_password, new_version).
        """
        exe = self.find_executable()
        if not exe:
            return False, "RustDesk executable not found. Install RustDesk service first.", "", 0

        pairing_key, current_version = get_or_create_pairing_info()
        new_version = current_version + 1
        new_pwd = derive_rustdesk_password(pairing_key, new_version)

        ok, msg = set_permanent_password(exe, new_pwd)
        if ok:
            save_pairing_info(pairing_key, new_version)
            return True, f"Permanent password rotated to version {new_version} and applied to RustDesk.", new_pwd, new_version
        return False, f"Failed to set password: {msg}", "", current_version

    def get_watchdog_setting(self) -> bool:
        """Check if background watchdog auto-keep-running is enabled."""
        from pc_agent.reporter import is_watchdog_enabled
        return is_watchdog_enabled()

    def set_watchdog_setting(self, enabled: bool) -> bool:
        """Enable or disable background watchdog auto-keep-running."""
        from pc_agent.reporter import set_watchdog_enabled
        set_watchdog_enabled(enabled, reason="Toggled by user in PC App")
        return True

    def get_repair_notice(self) -> Optional[Dict[str, Any]]:
        """Return unacknowledged repair notice if present."""
        from pc_agent.reporter import CANDIDATE_CONFIG_DIRS
        import json
        for d in CANDIDATE_CONFIG_DIRS:
            target = d / "repair_notice.json"
            if target.exists():
                try:
                    with open(target, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if not data.get("acknowledged", False):
                        return data
                except Exception:
                    pass
        return None

    def dismiss_repair_notice(self) -> bool:
        """Mark repair notice as acknowledged."""
        from pc_agent.reporter import CANDIDATE_CONFIG_DIRS
        import json
        dismissed = False
        for d in CANDIDATE_CONFIG_DIRS:
            target = d / "repair_notice.json"
            if target.exists():
                try:
                    with open(target, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    data["acknowledged"] = True
                    with open(target, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=2)
                    dismissed = True
                except Exception:
                    pass
        return dismissed

