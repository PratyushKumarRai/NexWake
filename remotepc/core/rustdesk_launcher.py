"""
Remote PC: RustDesk Session Launcher (remotepc/core/rustdesk_launcher.py)
Pre-configures client view style (Scale adaptive), places password on protected clipboard,
and launches remote desktop session targeting the PC's RustDesk ID.
"""

import os
import sys
import time
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple, List

from remotepc.core.clipboard import copy_hardened
from remotepc.core.view_style import ensure_scale_adaptive, clear_peer_cached_password, get_rustdesk_config_dir

def find_rustdesk_executable(search_dirs: Optional[List[Path]] = None) -> Optional[Path]:
    """Locate RustDesk client binary on this machine across standard paths and user folders."""
    user_home = Path(os.path.expanduser("~"))
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "RustDesk" / "rustdesk.exe",
        Path("C:/Program Files/RustDesk/rustdesk.exe"),
        Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "RustDesk" / "rustdesk.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "rustdesk" / "rustdesk.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "rustdesk" / "rustdesk.exe",
        user_home / "AppData" / "Local" / "rustdesk" / "rustdesk.exe",
        user_home / "AppData" / "Local" / "Programs" / "rustdesk" / "rustdesk.exe",
        Path.cwd() / "rustdesk.exe",
        Path(__file__).resolve().parent.parent.parent / "rustdesk.exe",
        Path(__file__).resolve().parent.parent / "rustdesk.exe",
    ]
    if search_dirs:
        for d in search_dirs:
            if d:
                candidates.append(Path(d) / "rustdesk.exe")

    for c in candidates:
        if c.exists():
            return c

    # Search Downloads and Desktop folders for standalone rustdesk executables
    for search_dir in [user_home / "Downloads", user_home / "Desktop"]:
        if search_dir.exists():
            try:
                for match in search_dir.glob("*rustdesk*.exe"):
                    if match.is_file():
                        return match
            except Exception:
                pass

    # Check system PATH
    which = shutil.which("rustdesk")
    if which:
        return Path(which)
    return None

class RustDeskLauncher:
    @staticmethod
    def get_executable() -> Optional[Path]:
        return find_rustdesk_executable()

    @classmethod
    def launch(
        cls,
        peer_id: str,
        password: Optional[str] = None,
        scale_adaptive: bool = True,
        target_resolution: Optional[Tuple[int, int]] = None
    ) -> Tuple[bool, str]:
        """
        Launches RustDesk session targeting remote peer ID:
        1. Configures Scale adaptive view style in client TOML before process start.
        2. Copies permanent password to protected clipboard with 30s auto-clear.
        3. Spawns detached RustDesk process.
        """
        if not peer_id or peer_id == "unknown":
            return False, "Invalid RustDesk target ID."

        # 1. Pre-configure display view style and clear any stale remembered peer passwords
        try:
            ensure_scale_adaptive(
                peer_id=peer_id,
                enable=scale_adaptive,
                force=True,
                target_resolution=target_resolution
            )
            cfg_dir = get_rustdesk_config_dir()
            if cfg_dir:
                clear_peer_cached_password(cfg_dir, peer_id)
        except Exception:
            pass

        # 2. Hardened clipboard fallback
        if password:
            copy_hardened(password, timeout_seconds=30)

        # 3. Locate executable
        exe = cls.get_executable()
        if not exe:
            # Fallback to Windows protocol handler
            if sys.platform == "win32":
                try:
                    os.startfile(f"rustdesk://{peer_id}")
                    return True, "Launched via Windows protocol handler (rustdesk://)"
                except Exception:
                    pass
            return False, (
                "RustDesk client is not installed on this machine.\n\n"
                "What to do next:\n"
                "1. Download official RustDesk from: https://rustdesk.com/ (or run 'python connect.py' to download with verification).\n"
                "2. Place rustdesk.exe in this folder."
            )

        # 4. Launch detached client process
        cmd = [str(exe), "--connect", peer_id]
        if password:
            cmd.extend(["--password", password])

        try:
            subprocess.Popen(
                cmd,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
                close_fds=True
            )
            return True, f"RustDesk remote session window opened for ID {peer_id}."
        except Exception as e:
            # Try direct ID launch without --connect flag
            try:
                subprocess.Popen([str(exe), peer_id], close_fds=True)
                return True, f"RustDesk session opened with direct ID {peer_id}."
            except Exception as e2:
                return False, f"Failed to spawn RustDesk process: {e2}"
