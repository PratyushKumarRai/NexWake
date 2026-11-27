"""
Remote PC: macOS Platform Implementation (Untested / Community Preview)
"""

import os
import subprocess
from pathlib import Path
from typing import List
from remotepc.platform.base import PlatformBase

class MacOSPlatform(PlatformBase):
    @property
    def name(self) -> str:
        return "macOS (Untested / Community Preview)"

    @property
    def is_tested(self) -> bool:
        return False

    def get_app_data_dir(self) -> Path:
        app_dir = Path.home() / "Library" / "Application Support" / "NexWake"
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir

    def is_dark_theme(self) -> bool:
        try:
            res = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"],
                capture_output=True,
                text=True,
                timeout=2
            )
            return "dark" in res.stdout.lower()
        except Exception:
            return False

    def get_preferred_fonts(self) -> List[str]:
        return [".AppleSystemUIFont", "SF Pro Text", "Helvetica Neue", "sans-serif"]
