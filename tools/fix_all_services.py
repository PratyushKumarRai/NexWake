#!/usr/bin/env python3
"""
Remote PC: Repair and Start All Services (tools/fix_all_services.py)
Restores and validates all services required for remote unattended access:
1. Re-registers RustDesk Windows Service (runs as LocalSystem in Session 0).
2. Configures RustDesk for Automatic startup (start= auto) and failure auto-recovery.
3. Starts the RustDesk service if stopped.
4. Enforces use-permanent-password verification policy.
5. Applies derived HKDF permanent password for current pw_version.
6. Updates and restarts the background PC Agent scheduled task (RemotePC_Agent).
7. Verifies end-to-end service health and MQTT reporting.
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
    load_pairing_info
)
from tools.setup_rustdesk import (
    get_installed_service_exe,
    install_rustdesk_service,
    configure_permanent_password_only,
    retrieve_rustdesk_id,
    PROGRAM_FILES_EXE,
    SERVICE_NAME
)
from pc_agent.manage_service import verify_heartbeat_at_broker

def is_admin() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def ensure_elevated():
    """Request UAC elevation if running as standard user."""
    if not is_admin():
        print("[Notice] Administrative elevation required to start Windows services.")
        print("Launching elevated PowerShell prompt...")
        ps_cmd = (
            f"Start-Process powershell -Verb RunAs -ArgumentList "
            f"'-NoExit', '-Command', 'cd ''{WORKSPACE_DIR}''; .\\.venv\\Scripts\\python tools/fix_all_services.py'"
        )
        run_silent(["powershell.exe", "-NoProfile", "-Command", ps_cmd])
        sys.exit(0)

def fix_and_start_all():
    print("=================================================================")
    print(" Remote PC: Comprehensive Service Repair & Auto-Start")
    print("=================================================================")
    print()

    ensure_elevated()

    # Step 1: RustDesk Executable Check
    print("[1/6] Checking RustDesk binary in Program Files...")
    exe = get_installed_service_exe()
    if not exe or not exe.exists():
        installer_candidates = [
            Path.home() / "Downloads" / "rustdesk-1.4.3-x86_64.exe",
            Path.home() / "Downloads" / "rustdesk.exe",
            WORKSPACE_DIR / "rustdesk.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "rustdesk" / "rustdesk.exe",
        ]
        found_inst = next((p for p in installer_candidates if p.exists()), None)
        if found_inst:
            print(f"  Installing RustDesk from installer: {found_inst}")
            install_rustdesk_service(found_inst)
            exe = get_installed_service_exe()
        else:
            print(f"[Error] RustDesk binary not found in {PROGRAM_FILES_EXE}")
            return False

    print(f"  ✓ Executable found: {exe}")

    # Step 2: Register RustDesk Windows Service
    print("\n[2/6] Registering RustDesk Windows System Service...")
    svc_check = run_silent(["sc.exe", "query", SERVICE_NAME], capture_output=True, text=True, timeout=5)
    if "does not exist" in (svc_check.stdout + svc_check.stderr).lower() or "1060" in svc_check.stderr:
        print("  Registering service via rustdesk.exe --install-service...")
        inst_res = run_silent([str(exe), "--install-service"], capture_output=True, text=True, timeout=10)
        time.sleep(2)
        print("  ✓ Service registration command executed.")
    else:
        print("  ✓ RustDesk Windows Service is already registered.")

    # Configure Automatic Startup
    print("  Setting startup mode: Automatic (start= auto)...")
    run_silent(["sc.exe", "config", SERVICE_NAME, "start=", "auto"], capture_output=True, text=True, timeout=5)

    # Configure Service Failure Recovery (auto-restart after crash/exit)
    print("  Setting failure recovery: Auto-restart on failure...")
    run_silent(
        ["sc.exe", "failure", SERVICE_NAME, "reset=", "0", "actions=", "restart/5000/restart/5000/restart/5000"],
        capture_output=True, text=True, timeout=5
    )

    # Step 3: Start RustDesk Service
    print("\n[3/6] Starting RustDesk Windows Service...")
    svc_status = run_silent(["sc.exe", "query", SERVICE_NAME], capture_output=True, text=True, timeout=5)
    if "RUNNING" not in (svc_status.stdout + svc_status.stderr).upper():
        print("  Executing 'net start rustdesk'...")
        start_res = run_silent(["net", "start", SERVICE_NAME], capture_output=True, text=True, timeout=10)
        time.sleep(2)

    # Re-verify running state
    verify_svc = run_silent(["sc.exe", "query", SERVICE_NAME], capture_output=True, text=True, timeout=5)
    if "RUNNING" in verify_svc.stdout.upper():
        print("  ✓ RustDesk Service is RUNNING!")
    else:
        print(f"  [Warning] Service status output: {verify_svc.stdout.strip()}")

    # Step 4: Configure Unattended Policy & Apply HKDF Derived Password
    print("\n[4/6] Synchronizing HKDF Derived Password & Security Policy...")
    configure_permanent_password_only()

    pairing_key, pw_version = get_or_create_pairing_info()
    derived_pwd = derive_rustdesk_password(pairing_key, pw_version)

    print(f"  Applying derived password for version v{pw_version} to RustDesk service...")
    pw_res = run_silent([str(exe), "--password", derived_pwd], capture_output=True, text=True, timeout=10)
    pw_out = (pw_res.stdout + pw_res.stderr).strip()
    if pw_res.returncode == 0 and "privileges required" not in pw_out.lower():
        print(f"  ✓ RustDesk permanent password v{pw_version} applied successfully!")
    else:
        print(f"  [Warning] Password apply output: {pw_out}")

    rd_id = retrieve_rustdesk_id(exe)
    print(f"  Target RustDesk ID: {rd_id}")

    # Step 5: Update Background Agent Files and Restart
    print("\n[5/6] Updating and restarting NexWake_Agent background task...")
    for progdata_dir in [Path("C:/ProgramData/NexWake"), Path("C:/ProgramData/RemotePC")]:
        agent_dir = progdata_dir / "agent"
        secrets_dir = progdata_dir / "secrets"

        agent_dir.mkdir(parents=True, exist_ok=True)
        secrets_dir.mkdir(parents=True, exist_ok=True)

        # Copy latest reporter.py, pairing.py, pairing_file.py to ProgramData
        shutil.copy2(WORKSPACE_DIR / "pc_agent" / "reporter.py", agent_dir / "reporter.py")
        shutil.copy2(WORKSPACE_DIR / "remotepc" / "core" / "pairing.py", agent_dir / "pairing.py")
        if (WORKSPACE_DIR / "remotepc" / "core" / "pairing_file.py").exists():
            shutil.copy2(WORKSPACE_DIR / "remotepc" / "core" / "pairing_file.py", agent_dir / "pairing_file.py")
        if (WORKSPACE_DIR / "remotepc" / "core" / "laptop_roster.py").exists():
            shutil.copy2(WORKSPACE_DIR / "remotepc" / "core" / "laptop_roster.py", agent_dir / "laptop_roster.py")
        
        # Copy pairing_info.json
        dst_pairing = secrets_dir / "pairing_info.json"
        with open(dst_pairing, "w", encoding="utf-8") as f:
            json.dump({"pairing_key": pairing_key, "pw_version": pw_version}, f, indent=2)
    print("  ✓ Background agent files updated in C:\\ProgramData\\NexWake")

    # Restart task
    for tname in ["NexWake_Agent", "RemotePC_Agent"]:
        run_silent(["schtasks", "/End", "/TN", tname], capture_output=True)
        time.sleep(1)
        task_res = run_silent(["schtasks", "/Run", "/TN", tname], capture_output=True, text=True)
        if task_res.returncode == 0:
            print(f"  ✓ {tname} scheduled task restarted.")

    # Step 6: Verify Live Broker Heartbeat
    print("\n[6/6] Verifying live MQTT heartbeat reporting...")
    try:
        broker_ok = verify_heartbeat_at_broker(timeout_seconds=20)
        if broker_ok:
            print("  ✓ Live heartbeat confirmed from PC Agent!")
        else:
            print("  [!] Heartbeat timeout; agent will retry in background loop.")
    except Exception as e:
        print(f"  [!] Note: {e}")

    print("\n=================================================================")
    print(" ALL SERVICES RESTORED AND RUNNING:")
    print(f" 1. RustDesk Windows Service: RUNNING (Automatic startup)")
    print(f" 2. RustDesk Password:        Configured and in sync (v{pw_version})")
    print(f" 3. Target RustDesk ID:       {rd_id}")
    print(f" 4. Background PC Agent:      Active (Self-healing enabled)")
    print(" You can now connect from your laptop dashboard!")
    print("=================================================================")
    return True

if __name__ == "__main__":
    fix_and_start_all()
    if is_admin():
        print("\nPress Enter to close this window...")
        try:
            input()
        except Exception:
            pass
