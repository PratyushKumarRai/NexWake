"""
Remote PC: Hardened Clipboard Engine (remotepc/core/clipboard.py)
Copies sensitive credentials to the clipboard with:
1. Windows Clipboard History exclusion (CanIncludeInClipboardHistory = 0)
2. Cloud Clipboard Sync exclusion (CanUploadToCloudClipboard = 0)
3. Automated timeout erasure (clears after N seconds if unchanged)
Cross-platform fallback for macOS (pbcopy) and Linux (wl-copy / xclip / xsel).
"""

import os
import sys
import time
import threading
from typing import Optional

def copy_hardened(text: str, timeout_seconds: int = 30) -> bool:
    """
    Copy sensitive string to clipboard with security flags and auto-clearing timer.
    """
    success = False

    if sys.platform == "win32":
        success = _win_set_clipboard(text)
    elif sys.platform == "darwin":
        success = _mac_set_clipboard(text)
    else:
        success = _linux_set_clipboard(text)

    if success and timeout_seconds > 0:
        # Launch background timer to clear clipboard if unchanged
        def _clear_worker():
            time.sleep(timeout_seconds)
            current = get_clipboard_text()
            if current == text:
                clear_clipboard()

        t = threading.Thread(target=_clear_worker, daemon=True)
        t.start()

    return success

def _open_clipboard_with_retry(user32, retries: int = 8, delay: float = 0.02) -> bool:
    """Attempt OpenClipboard with retry loop to handle Windows OS clipboard contention."""
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(delay)
    return False


def _win_set_clipboard(text: str) -> bool:
    """Windows API clipboard writer with history and cloud sync exclusion."""
    import ctypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    # Set 64-bit pointer return types
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.RegisterClipboardFormatW.restype = ctypes.c_uint
    user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    # Register Windows 10/11 clipboard privacy formats
    cf_history = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
    cf_cloud = user32.RegisterClipboardFormatW("CanUploadToCloudClipboard")
    cf_monitor = user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")

    if not _open_clipboard_with_retry(user32):
        return False

    try:
        user32.EmptyClipboard()

        # 1. Put Unicode text
        encoded = text.encode("utf-16-le") + b"\x00\x00"
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            return False
        ctypes.memmove(ptr, encoded, len(encoded))
        kernel32.GlobalUnlock(h_mem)
        user32.SetClipboardData(CF_UNICODETEXT, h_mem)

        # 2. Set security flags: DWORD 0 (Do NOT include in history / cloud)
        for fmt in [cf_history, cf_cloud, cf_monitor]:
            if fmt != 0:
                h_flag = kernel32.GlobalAlloc(GMEM_MOVEABLE, 4)
                if h_flag:
                    p_flag = kernel32.GlobalLock(h_flag)
                    if p_flag:
                        ctypes.memmove(p_flag, b"\x00\x00\x00\x00", 4)
                        kernel32.GlobalUnlock(h_flag)
                        user32.SetClipboardData(fmt, h_flag)

        return True
    finally:
        user32.CloseClipboard()

def _mac_set_clipboard(text: str) -> bool:
    import subprocess
    try:
        p = subprocess.Popen(["pbcopy"], stdin=subprocess.PIPE)
        p.communicate(text.encode("utf-8"))
        return p.returncode == 0
    except Exception:
        return False

def _linux_set_clipboard(text: str) -> bool:
    import subprocess
    for cmd in [["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]:
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            p.communicate(text.encode("utf-8"))
            if p.returncode == 0:
                return True
        except FileNotFoundError:
            continue
        except Exception:
            pass
    return False

def get_clipboard_text() -> str:
    """Retrieve current text from clipboard."""
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.GetClipboardData.restype = ctypes.c_void_p
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        CF_UNICODETEXT = 13

        if not _open_clipboard_with_retry(user32):
            return ""
        try:
            h_data = user32.GetClipboardData(CF_UNICODETEXT)
            if not h_data:
                return ""
            ptr = kernel32.GlobalLock(h_data)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(h_data)
        finally:
            user32.CloseClipboard()
    return ""

def clear_clipboard() -> bool:
    """Clear clipboard contents."""
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        if _open_clipboard_with_retry(user32):
            try:
                user32.EmptyClipboard()
                return True
            finally:
                user32.CloseClipboard()
    return False
