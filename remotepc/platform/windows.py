"""
Remote PC: Windows Platform Implementation (Tested)
Handles %LOCALAPPDATA% directories, Windows registry theme detection, and typography.
"""

import os
from pathlib import Path
from typing import List
from remotepc.platform.base import PlatformBase

class WindowsPlatform(PlatformBase):
    @property
    def name(self) -> str:
        return "Windows (Tested)"

    @property
    def is_tested(self) -> bool:
        return True

    def get_app_data_dir(self) -> Path:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            base = Path(local_app_data)
        else:
            base = Path.home() / "AppData" / "Local"
        app_dir = base / "NexWake"
        legacy_dir = base / "RemotePC"
        if not app_dir.exists() and legacy_dir.exists():
            import shutil
            try:
                shutil.copytree(legacy_dir, app_dir, dirs_exist_ok=True)
            except Exception:
                pass
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir

    def is_dark_theme(self) -> bool:
        """Query Windows Personalize registry key for AppsUseLightTheme."""
        try:
            import winreg
            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return val == 0
        except Exception:
            return False

    def get_preferred_fonts(self) -> List[str]:
        return ["Segoe UI", "Segoe UI Variable Display", "Arial", "sans-serif"]
