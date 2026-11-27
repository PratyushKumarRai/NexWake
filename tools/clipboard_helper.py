#!/usr/bin/env python3
"""
Remote PC: Hardened Clipboard Helper (tools/clipboard_helper.py)
Re-exports from remotepc.core.clipboard with standalone fallback for backward compatibility.
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

try:
    from remotepc.core.clipboard import (
        copy_hardened,
        get_clipboard_text,
        clear_clipboard,
        _win_set_clipboard,
        _mac_set_clipboard,
        _linux_set_clipboard
    )
except ImportError:
    import os
    import time
    import threading
    from typing import Optional

    def copy_hardened(text: str, timeout_seconds: int = 30) -> bool:
        success = False
        if sys.platform == "win32":
            success = _win_set_clipboard(text)
        elif sys.platform == "darwin":
            success = _mac_set_clipboard(text)
        else:
            success = _linux_set_clipboard(text)

        if success and timeout_seconds > 0:
            def _clear_worker():
                time.sleep(timeout_seconds)
                current = get_clipboard_text()
                if current == text:
                    clear_clipboard()
            t = threading.Thread(target=_clear_worker, daemon=True)
            t.start()
        return success

    def _win_set_clipboard(text: str) -> bool:
        import ctypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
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
        cf_history = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
        cf_cloud = user32.RegisterClipboardFormatW("CanUploadToCloudClipboard")
        cf_monitor = user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")

        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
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
            if not user32.OpenClipboard(None):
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
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            if user32.OpenClipboard(None):
                try:
                    user32.EmptyClipboard()
                    return True
                finally:
                    user32.CloseClipboard()
        return False
