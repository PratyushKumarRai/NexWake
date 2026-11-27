#!/usr/bin/env python3
"""
Remote PC: Reset Laptop State Utility (tools/reset_laptop.py)
Clears all stored credentials, pairing keys, and configurations on the laptop,
allowing the user to experience clean pairing from scratch.
"""

import os
import sys
import shutil
from pathlib import Path

# Add project root to sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

def main():
    print("=================================================================")
    print(" Remote PC: Resetting Laptop Configuration & Credentials")
    print("=================================================================")

    # 1. Clear OS Keyring entries
    try:
        import keyring
        cleared_keys = 0
        services_to_clear = [
            ("NexWake_Broker", "laptop"),
            ("NexWake_Pairing", "pairing_key"),
            ("NexWake_RustDesk", "default"),
            ("RemotePC_Broker", "laptop"),
            ("RemotePC_Pairing", "pairing_key"),
            ("RemotePC_RustDesk", "default")
        ]
        for service, user in services_to_clear:
            try:
                keyring.delete_password(service, user)
                cleared_keys += 1
            except Exception:
                pass
        print(f"  ✓ Cleared {cleared_keys} credentials from OS Credential Store (keyring).")
    except Exception as e:
        print(f"  [Notice] Keyring cleanup note: {e}")

    # 2. Clear AppData directory
    try:
        from remotepc.platforms import get_platform
        app_data = get_platform().get_app_data_dir()
        if app_data.exists():
            shutil.rmtree(app_data, ignore_errors=True)
            print(f"  ✓ Removed application data directory: {app_data}")
    except Exception:
        pass

    # Also clear standard LocalAppData path
    try:
        for folder in ["NexWake", "RemotePC"]:
            local_app = Path(os.environ.get("LOCALAPPDATA", "")) / folder
            if local_app.exists():
                shutil.rmtree(local_app, ignore_errors=True)
                print(f"  ✓ Removed local app data: {local_app}")
    except Exception:
        pass

    # 3. Clear any leftover credentials/profiles in current directory
    cur_dir = Path.cwd()
    leftovers = ["laptop_credentials.json", "pairing_info.json", "ca.crt"]
    for fname in leftovers:
        f = cur_dir / fname
        if f.exists():
            try:
                f.unlink()
                print(f"  ✓ Removed local file: {fname}")
            except Exception:
                pass

    print("\n=================================================================")
    print(" Laptop State Reset Complete!")
    print(" The laptop is now completely clean and unconfigured.")
    print(" Run 'run_dashboard.bat' to pair it freshly with your PC!")
    print("=================================================================")

if __name__ == "__main__":
    main()
