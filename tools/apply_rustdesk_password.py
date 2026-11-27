#!/usr/bin/env python3
"""
Remote PC: Apply Derived RustDesk Password to Windows Service (tools/apply_rustdesk_password.py)
Elevated utility to synchronize RustDesk permanent password with the HKDF-derived secret.
"""

import os
import sys
import time
import json
import shutil
import ctypes
import subprocess
from pathlib import Path

from remotepc.core.process_utils import run_silent

# Add project root to sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))

from remotepc.core.pairing import (
    get_or_create_pairing_info,
    derive_rustdesk_password,
    load_pairing_info,
    save_pairing_info
)
from tools.setup_rustdesk import get_installed_service_exe, set_permanent_password

def is_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def run_sync():
    print("=================================================================")
    print(" Remote PC: RustDesk Permanent Password Sync (Host PC)")
    print("=================================================================")
    print()

    key, version = get_or_create_pairing_info()
    if not key:
        print("[Error] No pairing key found. Initialize pairing_info.json first.")
        return False

    derived_pwd = derive_rustdesk_password(key, version)
    exe = get_installed_service_exe()
    if not exe or not exe.exists():
        print("[Error] RustDesk service executable not found at C:\\Program Files\\RustDesk\\rustdesk.exe")
        return False

    print(f"Target RustDesk Exe: {exe}")
    print(f"Password Version:    v{version}")
    print(f"Elevation Status:    {'Administrator (Elevated)' if is_admin() else 'Standard User'}")
    print()

    if not is_admin():
        print("Administrative privileges required to update the RustDesk Windows Service.")
        print("Requesting elevated prompt...")
        ps_cmd = (
            f"Start-Process powershell -Verb RunAs -ArgumentList "
            f"'-NoExit', '-Command', 'cd ''{WORKSPACE_DIR}''; .\\.venv\\Scripts\\python tools/apply_rustdesk_password.py'"
        )
        run_silent(["powershell.exe", "-NoProfile", "-Command", ps_cmd])
        return True

    # 1. Apply password to RustDesk
    print("[1/3] Setting RustDesk permanent password on Windows Service...")
    res = run_silent([str(exe), "--password", derived_pwd], capture_output=True, text=True, timeout=15)
    out = (res.stdout + res.stderr).strip()
    if res.returncode == 0 and "privileges required" not in out.lower():
        print(f"  ✓ RustDesk permanent password successfully updated to version v{version}!")
    else:
        print(f"  [Error] RustDesk returned: {out}")
        return False

    # 2. Sync pairing info and agent scripts to ProgramData
    print("\n[2/3] Updating background agent files in C:\\ProgramData\\NexWake...")
    for progdata_root in [Path("C:/ProgramData/NexWake"), Path("C:/ProgramData/RemotePC")]:
        progdata_sec = progdata_root / "secrets"
        progdata_sec.mkdir(parents=True, exist_ok=True)
        dst_pairing = progdata_sec / "pairing_info.json"
        with open(dst_pairing, "w", encoding="utf-8") as f:
            json.dump({"pairing_key": key, "pw_version": version}, f, indent=2)
        print(f"  ✓ Updated {dst_pairing}")

        agent_dir = progdata_root / "agent"
        agent_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(WORKSPACE_DIR / "pc_agent" / "reporter.py", agent_dir / "reporter.py")
        shutil.copy2(WORKSPACE_DIR / "remotepc" / "core" / "pairing.py", agent_dir / "pairing.py")
        print(f"  ✓ Updated agent scripts in {agent_dir}")

    # 3. Restart NexWake_Agent scheduled task
    print("\n[3/3] Restarting NexWake_Agent background task...")
    for tname in ["NexWake_Agent", "RemotePC_Agent"]:
        run_silent(["schtasks", "/End", "/TN", tname], capture_output=True)
        time.sleep(1)
        run_res = run_silent(["schtasks", "/Run", "/TN", tname], capture_output=True, text=True)
        if run_res.returncode == 0:
            print(f"  ✓ Scheduled task {tname} restarted successfully.")

    print("\n=================================================================")
    print(f" SUCCESS: RustDesk is now configured with Password v{version}!")
    print(" You can now click 'Connect' on your laptop dashboard.")
    print("=================================================================")
    return True

if __name__ == "__main__":
    success = run_sync()
    if is_admin():
        print("\nPress Enter to close this window...")
        try:
            input()
        except Exception:
            pass
