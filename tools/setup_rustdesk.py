#!/usr/bin/env python3
"""
Remote PC: RustDesk Service & Unattended Access Provisioner (tools/setup_rustdesk.py)
Configures RustDesk as a Windows service for Session 0 / pre-login access.
Sets a strong permanent password, disables temporary passwords, and caches the ID.
"""

import os
import sys
import re
import json
import time
import secrets
import argparse
import subprocess
from pathlib import Path
from typing import Optional, Tuple, List

from remotepc.core.process_utils import run_silent, popen_silent

SERVICE_NAME = "rustdesk"
KEYRING_SERVICE = "NexWake_RustDesk"

PROGRAM_FILES_EXE = Path("C:/Program Files/RustDesk/rustdesk.exe")
USER_APPDATA_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "rustdesk" / "rustdesk.exe"
KNOWN_EXE_PATHS = [
    PROGRAM_FILES_EXE,
    USER_APPDATA_EXE
]

CONFIG_CANDIDATE_PATHS = [
    Path("C:/Windows/ServiceProfiles/LocalService/AppData/Roaming/RustDesk/config/RustDesk2.toml"),
    Path("C:/Windows/ServiceProfiles/LocalService/AppData/Roaming/RustDesk/config/RustDesk.toml"),
    Path("C:/ProgramData/RustDesk/config/RustDesk2.toml"),
    Path("C:/ProgramData/RustDesk/config/RustDesk.toml"),
    Path(os.environ.get("APPDATA", "")) / "RustDesk" / "config" / "RustDesk2.toml",
    Path(os.environ.get("APPDATA", "")) / "RustDesk" / "config" / "RustDesk.toml"
]

def is_admin() -> bool:
    """Check if current process has administrative elevation."""
    if sys.platform != "win32":
        return os.geteuid() == 0  # type: ignore
    import ctypes
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def find_installer_exe() -> Optional[Path]:
    for p in KNOWN_EXE_PATHS:
        if p.exists():
            return p
    return None

def generate_strong_password(length: int = 16) -> str:
    """Generate a strong random alphanumeric password avoiding ambiguous characters."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    return "".join(secrets.choice(alphabet) for _ in range(length))

def get_installed_service_exe() -> Optional[Path]:
    if PROGRAM_FILES_EXE.exists():
        return PROGRAM_FILES_EXE
    return None

def install_rustdesk_service(installer_exe: Path) -> bool:
    """Install RustDesk system-wide as a Windows Service."""
    print("[1/4] Checking RustDesk Windows system service...")
    if PROGRAM_FILES_EXE.exists():
        print("  ✓ RustDesk is already installed in Program Files.")
    else:
        print(f"  Executing silent install via {installer_exe}...")
        # Use Popen with DEVNULL to prevent hanging on child processes inheriting stdout/stderr pipes
        proc = popen_silent([str(installer_exe), "--silent-install"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
        # Wait up to 15 seconds for Program Files binary to appear
        for _ in range(15):
            if PROGRAM_FILES_EXE.exists():
                break
            time.sleep(1)

    if not PROGRAM_FILES_EXE.exists():
        print("[Error] Failed to install RustDesk to Program Files.")
        return False

    # Ensure Windows service is registered
    svc_check = run_silent(["sc", "query", SERVICE_NAME], capture_output=True, text=True, timeout=5)
    if "does not exist" in svc_check.stderr or svc_check.returncode != 0:
        print("  Registering RustDesk Windows service...")
        run_silent([str(PROGRAM_FILES_EXE), "--install-service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        time.sleep(2)

    # Configure Automatic Startup
    run_silent(["sc.exe", "config", SERVICE_NAME, "start=", "auto"], capture_output=True, text=True, timeout=5)

    # Configure auto-restart on crash/exit
    run_silent(
        ["sc.exe", "failure", SERVICE_NAME, "reset=", "0", "actions=", "restart/5000/restart/5000/restart/5000"],
        capture_output=True, text=True, timeout=5
    )

    # Start service if not running
    svc_status = run_silent(["sc", "query", SERVICE_NAME], capture_output=True, text=True, timeout=5)
    if "RUNNING" not in svc_status.stdout:
        print("  Starting RustDesk service...")
        run_silent(["net", "start", SERVICE_NAME], capture_output=True, text=True, timeout=10)
        time.sleep(2)

    print("  ✓ RustDesk service is installed and running.")
    return True

def set_permanent_password(exe_path: Path, password: str) -> Tuple[bool, str]:
    """Execute rustdesk.exe --password to set permanent password, with UAC elevation fallback if needed."""
    print("[2/4] Setting strong permanent password for unattended access...")
    try:
        res = run_silent([str(exe_path), "--password", password], capture_output=True, text=True, timeout=10)
        out = (res.stdout + res.stderr).strip()
    except subprocess.TimeoutExpired:
        out = "Command timed out"
        return False, out

    # If privileges are required, attempt elevated execution on Windows
    if "privileges required" in out.lower() and sys.platform == "win32":
        try:
            ps_cmd = (
                f"$p = Start-Process -FilePath '{exe_path}' "
                f"-ArgumentList '--password', '{password}' "
                f"-Verb RunAs -PassThru -Wait; exit $p.ExitCode"
            )
            elev_res = run_silent(
                ["powershell.exe", "-NoProfile", "-Command", ps_cmd],
                capture_output=True, text=True, timeout=30
            )
            if elev_res.returncode == 0:
                return True, "Permanent password set successfully via elevated process."
            else:
                return False, f"Elevation declined or failed (exit code {elev_res.returncode})"
        except Exception as e:
            return False, f"Elevation request failed: {e}"

    # Mask password from any logged / printed strings
    safe_out = out.replace(password, "********")
    success = res.returncode == 0 and "privileges required" not in out.lower()
    return success, safe_out

def configure_permanent_password_only() -> List[Path]:
    """Configure RustDesk config files to enforce verification-method = 'use-permanent-password'."""
    print("[3/4] Configuring RustDesk to accept permanent password only (disabling temporary password)...")
    updated = []
    for cfg in CONFIG_CANDIDATE_PATHS:
        if cfg.exists():
            try:
                content = cfg.read_text(encoding="utf-8")
                if "verification-method" in content:
                    content = re.sub(
                        r'verification-method\s*=\s*["\'].*?["\']',
                        'verification-method = "use-permanent-password"',
                        content
                    )
                else:
                    if "[options]" in content:
                        content = content.replace("[options]", '[options]\nverification-method = "use-permanent-password"')
                    else:
                        content += '\n[options]\nverification-method = "use-permanent-password"\n'
                cfg.write_text(content, encoding="utf-8")
                updated.append(cfg)
                print(f"  ✓ Updated policy in: {cfg}")
            except Exception as e:
                print(f"  [Warning] Could not update {cfg}: {e}")

    # Restart service to apply configuration
    run_silent(["net", "stop", SERVICE_NAME], capture_output=True, text=True, timeout=10)
    time.sleep(1)
    run_silent(["net", "start", SERVICE_NAME], capture_output=True, text=True, timeout=10)
    return updated

def retrieve_rustdesk_id(exe_path: Path) -> str:
    """Retrieve RustDesk ID via official CLI."""
    try:
        res = run_silent([str(exe_path), "--get-id"], capture_output=True, text=True, timeout=5)
        rd_id = res.stdout.strip()
        if rd_id and rd_id.isdigit():
            return rd_id
    except subprocess.TimeoutExpired:
        pass
    
    # Try reading from config files
    for cfg in CONFIG_CANDIDATE_PATHS:
        if cfg.exists():
            try:
                content = cfg.read_text(encoding="utf-8")
                m = re.search(r'id\s*=\s*["\'](\d+)["\']', content)
                if m:
                    return m.group(1)
            except Exception:
                pass
    return "unknown"

def update_cached_id(rd_id: str):
    """Store discovered ID into local config files (never the password)."""
    candidate_cfgs = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "local_pc_config.json",
        Path("C:/ProgramData/NexWake/local_pc_config.json"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "local_pc_config.json",
        Path("C:/ProgramData/RemotePC/local_pc_config.json"),
        Path(__file__).resolve().parent.parent / "local_pc_config.json"
    ]
    for p in candidate_cfgs:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["rustdesk_id"] = rd_id
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
            except Exception:
                pass

def main():
    parser = argparse.ArgumentParser(description="NexWake: RustDesk Unattended Service Setup")
    parser.add_argument("--action", choices=["install", "verify", "show-id"], default="install",
                        help="Action to perform (default: install)")
    parser.add_argument("--device-id", default="", help="Device ID")

    args = parser.parse_args()

    if args.action == "show-id":
        exe = get_installed_service_exe() or find_installer_exe()
        if exe:
            print("RustDesk ID:", retrieve_rustdesk_id(exe))
        else:
            print("RustDesk executable not found.")
        return

    if not is_admin():
        print("\n=================================================================")
        print(" [Error] Administrator Privileges Required")
        print("=================================================================")
        print("Installing RustDesk as a Windows service requires Administrator elevation.")
        print("Please run this command in an elevated (Administrator) PowerShell:\n")
        print(f"  Start-Process powershell -Verb RunAs -ArgumentList \"-NoExit\", \"-Command\", \"cd '{WORKSPACE_DIR}'; .\\.venv\\Scripts\\python tools/setup_rustdesk.py\"")
        print("=================================================================\n")
        sys.exit(1)

    installer = find_installer_exe()
    if not installer:
        print("[Error] Could not find any rustdesk.exe executable to install.")
        sys.exit(1)

    print("=================================================================")
    print(" NexWake: RustDesk Unattended Access Provisioning")
    print("=================================================================")

    # Step 1: Install service
    if not install_rustdesk_service(installer):
        sys.exit(1)

    service_exe = PROGRAM_FILES_EXE

    # Step 2: Generate and set permanent password
    password = generate_strong_password(16)
    success, output = set_permanent_password(service_exe, password)
    if not success:
        print(f"[Error] Failed to set permanent password: {output}")
        sys.exit(1)
    print(f"  ✓ Password set successfully via CLI: {output or 'Command completed (code 0)'}")

    # Step 3: Configure permanent password only
    configure_permanent_password_only()

    # Step 4: Retrieve ID
    rd_id = retrieve_rustdesk_id(service_exe)
    if rd_id and rd_id != "unknown":
        update_cached_id(rd_id)
        print(f"  ✓ Discovered RustDesk ID: {rd_id}")
    else:
        print("  [!] Could not parse numeric ID via CLI.")

def show_password_gui(password: str, rd_id: str):
    """Show the password in a native graphical dialog with a copy button."""
    try:
        import tkinter as tk

        root = tk.Tk()
        root.title("Remote PC: RustDesk Credentials")
        root.geometry("500x300")
        root.resizable(False, False)
        root.eval('tk::PlaceWindow . center')
        root.attributes("-topmost", True)

        tk.Label(root, text="Remote PC Unattended Password", font=("Segoe UI", 14, "bold")).pack(pady=(15, 4))
        tk.Label(
            root,
            text="This password is shown ONLY on this physical screen.\nIt is never printed to terminal or saved in files.",
            font=("Segoe UI", 9),
            fg="#555"
        ).pack(pady=(0, 10))

        box = tk.Frame(root, bg="#f3f4f6", bd=1, relief="solid")
        box.pack(padx=25, fill="x", pady=5)

        tk.Label(box, text=f"RustDesk ID :  {rd_id}", font=("Segoe UI", 10, "bold"), bg="#f3f4f6").pack(anchor="w", padx=12, pady=(10, 4))

        pwd_entry = tk.Entry(box, font=("Consolas", 14, "bold"), justify="center", bd=1, relief="solid")
        pwd_entry.insert(0, password)
        pwd_entry.config(state="readonly")
        pwd_entry.pack(padx=12, fill="x", pady=(2, 10))

        def on_copy():
            root.clipboard_clear()
            root.clipboard_append(password)
            btn_copy.config(text="✓ Copied to Clipboard!", bg="#28a745")

        btn_copy = tk.Button(
            root,
            text="Copy Password to Clipboard",
            font=("Segoe UI", 10, "bold"),
            bg="#0078D7",
            fg="white",
            activebackground="#005A9E",
            activeforeground="white",
            padx=16,
            pady=6,
            command=on_copy
        )
        btn_copy.pack(pady=12)

        tk.Label(
            root,
            text="On your laptop: run run_save_password.bat and paste this password.",
            font=("Segoe UI", 9, "italic"),
            fg="#333"
        ).pack(pady=(0, 10))

        root.mainloop()
    except Exception as e:
        print(f"[Warning] GUI popup could not open ({e}).")

    # Step 5: Save password into local keyring
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, args.device_id, password)
        print("  ✓ Stored password in Windows Credential Manager (keyring).")
    except Exception as e:
        print(f"  [Warning] Could not save to keyring: {e}")

    # Display credentials ONCE on screen via GUI dialog (NEVER in console/logs)
    print("\n" + "=" * 64)
    print(" 🔐 RUSTDESK UNATTENDED ACCESS PROVISIONED")
    print("=" * 64)
    print(f" RustDesk ID        : {rd_id}")
    print(" Permanent Password : [Displayed in on-screen window with Copy button]")
    print("=" * 64)
    print(" NOTE: Password is NEVER printed to terminal, logs, MQTT, or files.")
    print("\n--- To Store Password in Your Laptop's OS Keyring ---")
    print("On your laptop, run 'run_save_password.bat' and paste the password.")
    print("=================================================================\n")

    show_password_gui(password, rd_id)

if __name__ == "__main__":
    main()
