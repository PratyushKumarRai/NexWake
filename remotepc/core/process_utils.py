"""
Remote PC: Process Utilities (remotepc/core/process_utils.py)
Provides silent subprocess execution primitives with CREATE_NO_WINDOW on Windows.
Guarantees zero console flashing during any background or CLI invocation.
"""

import os
import sys
import subprocess
from typing import Any

# Windows flag to suppress console window creation
NO_WINDOW_FLAG = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

def run_silent(cmd: Any, **kwargs) -> subprocess.CompletedProcess:
    """
    Execute subprocess.run with creationflags=CREATE_NO_WINDOW on Windows
    to prevent console window flashing.
    """
    if sys.platform == "win32":
        flags = kwargs.get("creationflags", 0)
        flags |= subprocess.CREATE_NO_WINDOW
        kwargs["creationflags"] = flags
    return subprocess.run(cmd, **kwargs)

def popen_silent(cmd: Any, **kwargs) -> subprocess.Popen:
    """
    Execute subprocess.Popen with creationflags=CREATE_NO_WINDOW on Windows
    to prevent console window flashing.
    """
    if sys.platform == "win32":
        flags = kwargs.get("creationflags", 0)
        flags |= subprocess.CREATE_NO_WINDOW
        kwargs["creationflags"] = flags
    return subprocess.Popen(cmd, **kwargs)
