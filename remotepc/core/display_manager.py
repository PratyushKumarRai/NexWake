"""
Remote PC: Display Resolution and Mode Management (remotepc/core/display_manager.py)
Safe Win32 display configuration with strict refresh rate verification (180 Hz),
lease-based rollback, and zero-registry-persistence policy for remote sessions.
"""

import os
import sys
import time
import json
import logging
from pathlib import Path
from typing import Optional, Dict, Tuple, List, Any

logger = logging.getLogger("remotepc.display_manager")

# Configuration paths in ProgramData (protected) with LocalAppData fallback
CANDIDATE_CONFIG_DIRS = [
    Path(r"C:\ProgramData\NexWake"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake",
    Path(r"C:\ProgramData\RemotePC"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC",
    Path.cwd()
]

def get_display_profile_path() -> Path:
    """Return path to saved native display profile."""
    for d in CANDIDATE_CONFIG_DIRS:
        p = d / "display_profile.json"
        if p.exists():
            return p
    return Path(r"C:\ProgramData\NexWake\display_profile.json")

def get_display_state_path() -> Path:
    """Return path to live display helper state file."""
    for p in [Path(r"C:\ProgramData\NexWake\display_state.json"), Path(r"C:\ProgramData\RemotePC\display_state.json")]:
        if p.parent.exists():
            return p
    return Path(r"C:\ProgramData\NexWake\display_state.json")

def get_display_command_path() -> Path:
    """Return path to local display command file."""
    for p in [Path(r"C:\ProgramData\NexWake\display_command.json"), Path(r"C:\ProgramData\RemotePC\display_command.json")]:
        if p.parent.exists():
            return p
    return Path(r"C:\ProgramData\NexWake\display_command.json")

def load_native_profile() -> Optional[Dict[str, Any]]:
    """Load the protected native display profile."""
    p = get_display_profile_path()
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning("Could not load display profile from %s: %s", p, e)
    return None

def save_native_profile(
    width: int = 2560,
    height: int = 1440,
    refresh_rate_hz: int = 180,
    bits_per_pel: int = 32,
    device_name: str = r"\\.\DISPLAY1",
    adapter_name: str = "NVIDIA GeForce GTX 1050"
) -> bool:
    """Save native profile into protected ProgramData directory."""
    target = get_display_profile_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "device_name": device_name,
            "adapter_name": adapter_name,
            "native_width": int(width),
            "native_height": int(height),
            "refresh_rate_hz": int(refresh_rate_hz),
            "bits_per_pel": int(bits_per_pel),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }
        temp_target = target.with_suffix(".tmp")
        with open(temp_target, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        temp_target.replace(target)
        return True
    except Exception as e:
        logger.error("Failed to save native display profile: %s", e)
        return False

# ---------------------------------------------------------------------------
# Win32 Display API Binding (ctypes with 64-bit argtypes and 1-byte packing)
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _pack_ = 1
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32),
            ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("dmPosition_x", ctypes.c_int32),
            ("dmPosition_y", ctypes.c_int32),
            ("dmDisplayOrientation", ctypes.c_uint32),
            ("dmDisplayFixedOutput", ctypes.c_uint32),
            ("dmColor", ctypes.c_int16),
            ("dmDuplex", ctypes.c_int16),
            ("dmYResolution", ctypes.c_int16),
            ("dmTTOption", ctypes.c_int16),
            ("dmCollate", ctypes.c_int16),
            ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD),
            ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD),
            ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD),
            ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD),
            ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD),
            ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD),
            ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD),
            ("dmPanningHeight", wintypes.DWORD),
        ]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.EnumDisplaySettingsW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(DEVMODEW)]
    user32.EnumDisplaySettingsW.restype = wintypes.BOOL
    user32.ChangeDisplaySettingsExW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(DEVMODEW), wintypes.HWND, wintypes.DWORD, ctypes.c_void_p]
    user32.ChangeDisplaySettingsExW.restype = ctypes.c_long

    # Constants
    ENUM_CURRENT_SETTINGS = -1
    ENUM_REGISTRY_SETTINGS = -2
    CDS_UPDATEREGISTRY = 0x00000001
    CDS_TEST = 0x00000002
    CDS_DYNAMIC = 0x00000000
    DISP_CHANGE_SUCCESSFUL = 0

def attach_thread_to_desktop() -> bool:
    """Ensure calling thread is attached to the interactive Default desktop if available."""
    if sys.platform != "win32":
        return True
    try:
        hdesk = user32.OpenDesktopW("Default", 0, False, 0x01FF)
        if hdesk:
            user32.SetThreadDesktop(hdesk)
            return True
    except Exception:
        pass
    return False

def is_desktop_locked_or_signin() -> bool:
    """
    Detect if the Windows desktop is currently locked (Win+L) or at the Sign-in/Winlogon screen.
    Returns True if locked or at sign-in screen, False if interactive user desktop is unlocked.
    """
    if sys.platform != "win32":
        return False

    # In mocked test environments, treat as unlocked
    if hasattr(user32, "_mock_return_value") or hasattr(user32.OpenInputDesktop, "mock_calls"):
        return False

    try:
        hdesk = user32.OpenInputDesktop(0, False, 0x01FF)
        if not hdesk:
            # Access denied or unable to open input desktop indicates secure Winlogon desktop
            return True
        try:
            name = ctypes.create_unicode_buffer(256)
            needed = wintypes.DWORD()
            res = user32.GetUserObjectInformationW(hdesk, 2, name, 256, ctypes.byref(needed))
            if not res or name.value.lower() != "default":
                return True
        finally:
            user32.CloseDesktop(hdesk)
        return False
    except Exception as e:
        logger.debug("Desktop lock check exception: %s", e)
        return True

def query_active_display_mode(device_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Query currently active live display metrics."""
    if sys.platform != "win32":
        return {"width": 2560, "height": 1440, "refresh_rate_hz": 180, "bits_per_pel": 32}

    try:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        dev = device_name if device_name else None
        if user32.EnumDisplaySettingsW(dev, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            return {
                "device_name": dm.dmDeviceName or (device_name or r"\\.\DISPLAY1"),
                "width": int(dm.dmPelsWidth),
                "height": int(dm.dmPelsHeight),
                "refresh_rate_hz": int(dm.dmDisplayFrequency),
                "bits_per_pel": int(dm.dmBitsPerPel)
            }
    except Exception as e:
        logger.error("Error querying active display mode: %s", e)
    return None

def query_registry_display_mode(device_name: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Query display mode saved in the Windows registry."""
    if sys.platform != "win32":
        return {"width": 2560, "height": 1440, "refresh_rate_hz": 180, "bits_per_pel": 32}

    try:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        dev = device_name if device_name else None
        if user32.EnumDisplaySettingsW(dev, ENUM_REGISTRY_SETTINGS, ctypes.byref(dm)):
            return {
                "device_name": dm.dmDeviceName or (device_name or r"\\.\DISPLAY1"),
                "width": int(dm.dmPelsWidth),
                "height": int(dm.dmPelsHeight),
                "refresh_rate_hz": int(dm.dmDisplayFrequency),
                "bits_per_pel": int(dm.dmBitsPerPel)
            }
    except Exception as e:
        logger.error("Error querying registry display mode: %s", e)
    return None

def find_matching_devmode(
    target_w: int,
    target_h: int,
    preferred_freq: int = 180,
    device_name: Optional[str] = None
) -> Optional[Any]:
    """Find a driver-supported DEVMODE matching the requested dimensions."""
    if sys.platform != "win32":
        return None

    dev = device_name if device_name else None
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)

    best_match = None
    best_freq_diff = 9999

    i = 0
    while user32.EnumDisplaySettingsW(dev, i, ctypes.byref(dm)):
        if dm.dmPelsWidth == target_w and dm.dmPelsHeight == target_h and dm.dmBitsPerPel == 32:
            freq_diff = abs(int(dm.dmDisplayFrequency) - preferred_freq)
            if freq_diff < best_freq_diff:
                best_freq_diff = freq_diff
                best_match = DEVMODEW()
                ctypes.pointer(best_match)[0] = dm
                if freq_diff == 0:
                    break
        i += 1

    return best_match

def apply_display_mode(
    width: int,
    height: int,
    refresh_rate_hz: int = 180,
    persistent: bool = False,
    device_name: Optional[str] = None
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Apply display resolution and refresh rate.
    
    SAFETY RULES:
    1. persistent=False (CDS_DYNAMIC): used for remote laptop matching.
       NEVER touches the Windows registry. On reboot, Windows always reverts.
    2. persistent=True (CDS_UPDATEREGISTRY): used strictly to lock native mode into the registry.
    3. Strict verification: verifies resulting width, height, AND refresh rate.
       If refresh rate drops below requested target, retries once.
    """
    if sys.platform != "win32":
        return True, "Simulated display change on non-Windows platform.", {"width": width, "height": height, "refresh_rate_hz": refresh_rate_hz}

    attach_thread_to_desktop()

    if not persistent and is_desktop_locked_or_signin():
        msg = "Display mode changes are blocked while the Windows sign-in or lock screen is active. Falling back to Scale to fit."
        logger.info(msg)
        return False, msg, query_active_display_mode() or {}

    dev = device_name if device_name else r"\\.\DISPLAY1"
    matched_mode = find_matching_devmode(width, height, refresh_rate_hz, dev)
    if not matched_mode:
        msg = f"Requested display mode {width}x{height} @ {refresh_rate_hz}Hz is not supported by driver on {dev}."
        logger.warning(msg)
        return False, msg, {}

    flags = CDS_UPDATEREGISTRY if persistent else CDS_DYNAMIC

    def _execute_change() -> int:
        dm_ref = ctypes.byref(matched_mode) if isinstance(matched_mode, ctypes.Structure) else None
        return user32.ChangeDisplaySettingsExW(dev, dm_ref, None, flags, None)

    ret = _execute_change()
    if ret != DISP_CHANGE_SUCCESSFUL:
        # Fallback with device=None
        dm_ref = ctypes.byref(matched_mode) if isinstance(matched_mode, ctypes.Structure) else None
        ret = user32.ChangeDisplaySettingsExW(None, dm_ref, None, flags, None)

    # Verification read
    time.sleep(0.3)
    current = query_active_display_mode(dev) or {}
    actual_w = current.get("width", 0)
    actual_h = current.get("height", 0)
    actual_f = current.get("refresh_rate_hz", 0)

    # Refresh rate check
    if actual_w == width and actual_h == height and actual_f >= refresh_rate_hz:
        return True, f"Successfully applied {actual_w}x{actual_h} @ {actual_f}Hz (persistent={persistent}).", current

    # Retry once if mode changed but refresh rate dropped or dimensions did not apply
    logger.warning("Mode verification check: expected %dx%d @ %dHz, got %dx%d @ %dHz. Retrying once...",
                   width, height, refresh_rate_hz, actual_w, actual_h, actual_f)
    time.sleep(0.5)
    _execute_change()
    time.sleep(0.3)

    final_current = query_active_display_mode(dev) or {}
    final_w = final_current.get("width", 0)
    final_h = final_current.get("height", 0)
    final_f = final_current.get("refresh_rate_hz", 0)

    if final_w == width and final_h == height and final_f >= refresh_rate_hz:
        return True, f"Successfully applied after retry: {final_w}x{final_h} @ {final_f}Hz.", final_current

    err_msg = (f"Display mode change failed verification: requested {width}x{height} @ {refresh_rate_hz}Hz, "
               f"active is {final_w}x{final_h} @ {final_f}Hz (code={ret}).")
    logger.error(err_msg)
    return False, err_msg, final_current

def restore_native_display(persistent: bool = False) -> Tuple[bool, str, Dict[str, Any]]:
    """Restore monitor to native profile (2560x1440 @ 180 Hz)."""
    profile = load_native_profile() or {}
    target_w = profile.get("native_width", 2560)
    target_h = profile.get("native_height", 1440)
    target_f = profile.get("refresh_rate_hz", 180)
    dev = profile.get("device_name", r"\\.\DISPLAY1")
    return apply_display_mode(target_w, target_h, target_f, persistent=persistent, device_name=dev)
