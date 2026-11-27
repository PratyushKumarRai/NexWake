"""
Remote PC: Platform Abstraction Layer
Provides cross-platform paths, theme detection, and system fonts.
Windows is the tested platform for v1; macOS and Linux are community/untested.
"""

from pathlib import Path
from remotepc.platform.base import PlatformBase

def get_platform() -> PlatformBase:
    import sys
    if sys.platform == "win32":
        from remotepc.platform.windows import WindowsPlatform
        return WindowsPlatform()
    elif sys.platform == "darwin":
        from remotepc.platform.macos import MacOSPlatform
        return MacOSPlatform()
    else:
        from remotepc.platform.linux import LinuxPlatform
        return LinuxPlatform()
