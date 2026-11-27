"""
Remote PC: PC App Platform Package (pc_app/platforms/__init__.py)
"""

import sys
from pc_app.platforms.base import WakeConfigurator

def get_wake_configurator() -> WakeConfigurator:
    """Return the platform-specific WakeConfigurator."""
    if sys.platform == "win32":
        from pc_app.platforms.windows import WindowsWakeConfigurator
        return WindowsWakeConfigurator()
    raise NotImplementedError(f"Platform {sys.platform} is not currently supported for PC App.")
