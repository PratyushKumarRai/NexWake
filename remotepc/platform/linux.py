"""
Remote PC: Linux Platform Implementation (Untested / Community Preview)
"""

import os
import subprocess
from pathlib import Path
from typing import List
from remotepc.platform.base import PlatformBase

class LinuxPlatform(PlatformBase):
    @property
    def name(self) -> str:
        return "Linux (Untested / Community Preview)"

    @property
    def is_tested(self) -> bool:
        return False

    def get_app_data_dir(self) -> Path:
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        if xdg_config:
            base = Path(xdg_config)
        else:
            base = Path.home() / ".config"
        app_dir = base / "remotepc"
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir

    def is_dark_theme(self) -> bool:
        try:
            res = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                capture_output=True,
                text=True,
                timeout=2
            )
            return "dark" in res.stdout.lower()
        except Exception:
            return False

    def get_preferred_fonts(self) -> List[str]:
        return ["Ubuntu", "DejaVu Sans", "Liberation Sans", "sans-serif"]
