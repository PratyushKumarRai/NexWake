"""
Remote PC: Display Resolution Manager & Safety Net (remotepc/core/display.py)
Manages dynamic display resolution matching for remote sessions:
1. Detects laptop physical screen resolution and selects closest 16:9 match.
2. Records host original resolution prior to any modification into persistent display_state.json.
3. Restores native resolution on disconnect, on-demand button click, or system reboot.
4. Provides graceful fallback to 'Scale adaptive' if dynamic resolution cannot be applied
   (e.g. at Windows Session 0 Winlogon sign-in screen).
"""

import os
import sys
import json
import time
import logging
from pathlib import Path
from typing import Optional, Tuple, List, Dict

logger = logging.getLogger("remotepc.display")

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC"
if not os.environ.get("LOCALAPPDATA"):
    STATE_DIR = Path.home() / ".remotepc"
DISPLAY_STATE_FILE = STATE_DIR / "display_state.json"

def get_current_resolution() -> Optional[Tuple[int, int, int]]:
    """
    Returns (width, height, refresh_rate_hz) for the primary display.
    """
    if sys.platform != "win32":
        return None

    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [
            ('dmDeviceName', wintypes.WCHAR * 32),
            ('dmSpecVersion', wintypes.WORD),
            ('dmDriverVersion', wintypes.WORD),
            ('dmSize', wintypes.WORD),
            ('dmDriverExtra', wintypes.WORD),
            ('dmFields', wintypes.DWORD),
            ('dmPositionX', wintypes.LONG),
            ('dmPositionY', wintypes.LONG),
            ('dmDisplayOrientation', wintypes.DWORD),
            ('dmDisplayFixedOutput', wintypes.DWORD),
            ('dmColor', wintypes.SHORT),
            ('dmDuplex', wintypes.SHORT),
            ('dmYResolution', wintypes.SHORT),
            ('dmTTOption', wintypes.SHORT),
            ('dmCollate', wintypes.SHORT),
            ('dmFormName', wintypes.WCHAR * 32),
            ('dmLogPixels', wintypes.WORD),
            ('dmBitsPerPel', wintypes.DWORD),
            ('dmPelsWidth', wintypes.DWORD),
            ('dmPelsHeight', wintypes.DWORD),
            ('dmDisplayFlags', wintypes.DWORD),
            ('dmDisplayFrequency', wintypes.DWORD),
            ('dmICMMethod', wintypes.DWORD),
            ('dmICMIntent', wintypes.DWORD),
            ('dmMediaType', wintypes.DWORD),
            ('dmDitherType', wintypes.DWORD),
            ('dmReserved1', wintypes.DWORD),
            ('dmReserved2', wintypes.DWORD),
            ('dmPanningWidth', wintypes.DWORD),
            ('dmPanningHeight', wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    ENUM_CURRENT_SETTINGS = -1

    if user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
        return (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
    return None

def get_supported_modes() -> List[Tuple[int, int, int]]:
    """Enumerate all supported modes (width, height, frequency) for the primary monitor."""
    if sys.platform != "win32":
        return []

    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [
            ('dmDeviceName', wintypes.WCHAR * 32),
            ('dmSpecVersion', wintypes.WORD),
            ('dmDriverVersion', wintypes.WORD),
            ('dmSize', wintypes.WORD),
            ('dmDriverExtra', wintypes.WORD),
            ('dmFields', wintypes.DWORD),
            ('dmPositionX', wintypes.LONG),
            ('dmPositionY', wintypes.LONG),
            ('dmDisplayOrientation', wintypes.DWORD),
            ('dmDisplayFixedOutput', wintypes.DWORD),
            ('dmColor', wintypes.SHORT),
            ('dmDuplex', wintypes.SHORT),
            ('dmYResolution', wintypes.SHORT),
            ('dmTTOption', wintypes.SHORT),
            ('dmCollate', wintypes.SHORT),
            ('dmFormName', wintypes.WCHAR * 32),
            ('dmLogPixels', wintypes.WORD),
            ('dmBitsPerPel', wintypes.DWORD),
            ('dmPelsWidth', wintypes.DWORD),
            ('dmPelsHeight', wintypes.DWORD),
            ('dmDisplayFlags', wintypes.DWORD),
            ('dmDisplayFrequency', wintypes.DWORD),
            ('dmICMMethod', wintypes.DWORD),
            ('dmICMIntent', wintypes.DWORD),
            ('dmMediaType', wintypes.DWORD),
            ('dmDitherType', wintypes.DWORD),
            ('dmReserved1', wintypes.DWORD),
            ('dmReserved2', wintypes.DWORD),
            ('dmPanningWidth', wintypes.DWORD),
            ('dmPanningHeight', wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)

    modes = []
    i = 0
    while user32.EnumDisplaySettingsW(None, i, ctypes.byref(dm)):
        modes.append((dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency))
        i += 1
    return modes

def find_best_mode_match(target_w: int, target_h: int) -> Optional[Tuple[int, int, int]]:
    """
    Find best supported display mode matching target width, height, and highest refresh rate.
    """
    modes = get_supported_modes()
    matches = [m for m in modes if m[0] == target_w and m[1] == target_h]
    if matches:
        # Pick highest refresh rate available for stability
        return max(matches, key=lambda m: m[2])

    # If exact resolution not found, find closest 16:9 resolution
    target_ratio = target_w / max(1, target_h)
    ratio_matches = [m for m in modes if abs((m[0] / max(1, m[1])) - target_ratio) < 0.05]
    if ratio_matches:
        # Closest by pixel count
        return min(ratio_matches, key=lambda m: abs((m[0] * m[1]) - (target_w * target_h)))
    return None

def save_original_mode(width: int, height: int, frequency: int):
    """Persist original display resolution to disk before applying session changes."""
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "original_width": width,
            "original_height": height,
            "original_frequency": frequency,
            "changed_at": time.time()
        }
        with open(DISPLAY_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.warning("Could not persist display state: %s", e)

def set_display_resolution(target_w: int, target_h: int) -> Tuple[bool, str]:
    """
    Change primary display resolution.
    Records native resolution to display_state.json if not already saved.
    """
    if sys.platform != "win32":
        return False, "Resolution matching is only supported on Windows host."

    curr = get_current_resolution()
    if not curr:
        return False, "Could not determine current display settings."

    curr_w, curr_h, curr_freq = curr
    if curr_w == target_w and curr_h == target_h:
        return True, f"Display is already at {target_w}x{target_h}."

    # Save original resolution if not already stored
    if not DISPLAY_STATE_FILE.exists():
        save_original_mode(curr_w, curr_h, curr_freq)

    target_mode = find_best_mode_match(target_w, target_h)
    if not target_mode:
        return False, f"Target resolution {target_w}x{target_h} is not supported by the display adapter."

    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [
            ('dmDeviceName', wintypes.WCHAR * 32),
            ('dmSpecVersion', wintypes.WORD),
            ('dmDriverVersion', wintypes.WORD),
            ('dmSize', wintypes.WORD),
            ('dmDriverExtra', wintypes.WORD),
            ('dmFields', wintypes.DWORD),
            ('dmPositionX', wintypes.LONG),
            ('dmPositionY', wintypes.LONG),
            ('dmDisplayOrientation', wintypes.DWORD),
            ('dmDisplayFixedOutput', wintypes.DWORD),
            ('dmColor', wintypes.SHORT),
            ('dmDuplex', wintypes.SHORT),
            ('dmYResolution', wintypes.SHORT),
            ('dmTTOption', wintypes.SHORT),
            ('dmCollate', wintypes.SHORT),
            ('dmFormName', wintypes.WCHAR * 32),
            ('dmLogPixels', wintypes.WORD),
            ('dmBitsPerPel', wintypes.DWORD),
            ('dmPelsWidth', wintypes.DWORD),
            ('dmPelsHeight', wintypes.DWORD),
            ('dmDisplayFlags', wintypes.DWORD),
            ('dmDisplayFrequency', wintypes.DWORD),
            ('dmICMMethod', wintypes.DWORD),
            ('dmICMIntent', wintypes.DWORD),
            ('dmMediaType', wintypes.DWORD),
            ('dmDitherType', wintypes.DWORD),
            ('dmReserved1', wintypes.DWORD),
            ('dmReserved2', wintypes.DWORD),
            ('dmPanningWidth', wintypes.DWORD),
            ('dmPanningHeight', wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    dm.dmPelsWidth = target_mode[0]
    dm.dmPelsHeight = target_mode[1]
    dm.dmDisplayFrequency = target_mode[2]
    dm.dmFields = 0x00080000 | 0x00100000 | 0x00400000  # WIDTH | HEIGHT | FREQUENCY

    CDS_DYNAMIC = 0
    res = user32.ChangeDisplaySettingsW(ctypes.byref(dm), CDS_DYNAMIC)
    if res == 0:
        return True, f"Successfully switched PC resolution to {target_w}x{target_h} @ {target_mode[2]}Hz."
    elif res == -1:
        # Fall back to testing without frequency
        dm.dmFields = 0x00080000 | 0x00100000
        res2 = user32.ChangeDisplaySettingsW(ctypes.byref(dm), CDS_DYNAMIC)
        if res2 == 0:
            return True, f"Successfully switched PC resolution to {target_w}x{target_h}."
        return False, f"Display driver rejected resolution change (code {res}). Falling back to scale adaptive."
    else:
        return False, f"Failed to switch resolution (error code {res}). Falling back to scale adaptive."

def restore_original_resolution() -> Tuple[bool, str]:
    """Restore original resolution saved in display_state.json."""
    if not DISPLAY_STATE_FILE.exists():
        # Fallback to resetting to registry defaults
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            res = user32.ChangeDisplaySettingsW(None, 0)
            if res == 0:
                return True, "Restored default display resolution from Windows configuration."
        return False, "No previous resolution state was recorded."

    try:
        with open(DISPLAY_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        orig_w = data.get("original_width")
        orig_h = data.get("original_height")
        if orig_w and orig_h:
            ok, msg = set_display_resolution(orig_w, orig_h)
            if ok:
                try:
                    DISPLAY_STATE_FILE.unlink(missing_ok=True)
                except Exception:
                    pass
                return True, f"Restored native resolution {orig_w}x{orig_h}."
            return False, f"Failed to restore native resolution: {msg}"
    except Exception as e:
        return False, f"Error restoring resolution: {e}"

    return False, "Could not restore resolution."
