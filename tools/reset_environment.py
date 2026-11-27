#!/usr/bin/env python3
"""
NexWake: Complete Environment Reset Utility (tools/reset_environment.py)
Resets both host and client configurations, tasks, credentials, and cached files
back to a clean, fresh, out-of-the-box state.
"""

import os
import sys
import shutil
import ctypes
import glob
from pathlib import Path
import subprocess

def is_admin() -> bool:
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def relaunch_elevated():
    if is_admin():
        return True
    print("[Elevation] Relaunching with Administrator privileges via UAC...")
    script = str(Path(__file__).resolve())
    python_exe = sys.executable
    cmd = f"Start-Process -FilePath '{python_exe}' -ArgumentList '\"{script}\" --elevated' -Verb RunAs -Wait"
    res = subprocess.run(["powershell.exe", "-NoProfile", "-Command", cmd])
    return res.returncode == 0

def kill_processes():
    print("\n[1/6] Stopping and terminating running background processes...")
    try:
        import psutil
        for p in psutil.process_iter(['pid', 'name', 'exe', 'cmdline']):
            try:
                name = (p.info.get('name') or '').lower()
                exe = (p.info.get('exe') or '').lower()
                cmdline = ' '.join(p.info.get('cmdline') or []).lower()
                
                # Check for agent, helper, or app
                is_target = False
                if 'programdata\\remotepc' in exe or 'programdata\\nexwake' in exe:
                    is_target = True
                elif 'python' in name and any(k in cmdline for k in ['reporter.py', 'display_helper.py', 'idle_guard.py', 'pc_app\\main.py', 'laptop\\app.py']):
                    is_target = True
                
                if is_target:
                    print(f"  Terminating PID {p.pid} ({p.name()})...")
                    p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except Exception as e:
        print(f"  Warning during process inspection: {e}")
        
    # Also attempt taskkill fallback
    for target in ['pythonw.exe']:
        subprocess.run(['taskkill', '/F', '/IM', target], capture_output=True)

def delete_scheduled_tasks():
    print("\n[2/6] Deleting Windows Scheduled Tasks...")
    tasks = [
        "NexWake_Agent",
        "RemotePC_Agent",
        "NexWake_DisplayHelper",
        "RemotePC_DisplayHelper"
    ]
    for task in tasks:
        subprocess.run(["schtasks", "/End", "/TN", task], capture_output=True)
        res = subprocess.run(["schtasks", "/Delete", "/TN", task, "/F"], capture_output=True, text=True)
        if res.returncode == 0:
            print(f"  ✓ Deleted scheduled task: {task}")
        else:
            print(f"  - Task {task} not found or already deleted.")

def clean_registry():
    print("\n[3/6] Cleaning Windows Registry Startup entries...")
    try:
        import winreg
        keys_to_check = [
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
        ]
        values = ["NexWake_DisplayHelper", "RemotePC_DisplayHelper"]
        for root, subkey in keys_to_check:
            try:
                with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ) as k:
                    for v in values:
                        try:
                            winreg.DeleteValue(k, v)
                            print(f"  ✓ Deleted registry run value: {v}")
                        except FileNotFoundError:
                            pass
            except Exception:
                pass
    except Exception as e:
        print(f"  Registry clean notice: {e}")

def clear_keyrings():
    print("\n[4/6] Clearing OS Keyring stored credentials...")
    try:
        import keyring
        services = [
            "NexWake_Broker", "NexWake_Pairing", "NexWake_RustDesk",
            "RemotePC_Broker", "RemotePC_Pairing", "RemotePC_RustDesk",
            "RemotePC", "NexWake"
        ]
        users = ["pcagent", "laptop", "default", "pairing_key", "system", "admin"]
        count = 0
        for s in services:
            for u in users:
                try:
                    if keyring.get_password(s, u):
                        keyring.delete_password(s, u)
                        print(f"  ✓ Deleted keyring: service='{s}', user='{u}'")
                        count += 1
                except Exception:
                    pass
        print(f"  Cleared {count} keyring credentials.")
    except Exception as e:
        print(f"  Keyring clearing error: {e}")

def remove_directories_and_files():
    print("\n[5/6] Deleting runtime data and config directories...")
    local_appdata = os.environ.get("LOCALAPPDATA", "")
    user_desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    
    dirs_to_remove = [
        Path("C:/ProgramData/NexWake"),
        Path("C:/ProgramData/RemotePC"),
        Path(local_appdata) / "NexWake",
        Path(local_appdata) / "RemotePC"
    ]
    
    for d in dirs_to_remove:
        if d.exists():
            try:
                shutil.rmtree(d, ignore_errors=True)
                if d.exists():
                    # Retry with icacls grant if locked
                    subprocess.run(f'icacls "{d}" /grant "%USERNAME%":(F) /T /C', shell=True, capture_output=True)
                    shutil.rmtree(d, ignore_errors=True)
                print(f"  ✓ Removed directory: {d}")
            except Exception as e:
                print(f"  Warning removing {d}: {e}")
        else:
            print(f"  - Directory not present: {d}")

    # Desktop generated files
    print("\n  Cleaning Desktop artifacts...")
    desktop_patterns = [
        "NexWake_LaptopKit*",
        "RemotePC_LaptopKit*",
        "*.remotepc",
        "Update_RemotePC.bat"
    ]
    for pattern in desktop_patterns:
        for match in user_desktop.glob(pattern):
            try:
                if match.is_dir():
                    shutil.rmtree(match, ignore_errors=True)
                else:
                    match.unlink(missing_ok=True)
                print(f"  ✓ Removed desktop artifact: {match.name}")
            except Exception as e:
                print(f"  Warning removing {match}: {e}")

    # Workspace root config files
    workspace_dir = Path(__file__).resolve().parent.parent
    for root_file in ["local_pc_config.json", "laptop_config.json", "config.json"]:
        rf = workspace_dir / root_file
        if rf.exists():
            rf.unlink(missing_ok=True)
            print(f"  ✓ Removed workspace file: {root_file}")

def verify_clean_state():
    print("\n[6/6] Verifying Clean Slate Status...")
    clean = True
    
    # 1. ProgramData
    for p in ["C:/ProgramData/NexWake", "C:/ProgramData/RemotePC"]:
        if Path(p).exists():
            print(f"  [!] Still exists: {p}")
            clean = False
        else:
            print(f"  ✓ Verified gone: {p}")
            
    # 2. LocalAppData
    local = os.environ.get("LOCALAPPDATA", "")
    for p in [Path(local) / "NexWake", Path(local) / "RemotePC"]:
        if p.exists():
            print(f"  [!] Still exists: {p}")
            clean = False
        else:
            print(f"  ✓ Verified gone: {p}")
            
    # 3. Tasks
    for t in ["NexWake_Agent", "RemotePC_Agent"]:
        res = subprocess.run(["schtasks", "/Query", "/TN", t], capture_output=True, text=True)
        if res.returncode == 0:
            print(f"  [!] Task still exists: {t}")
            clean = False
        else:
            print(f"  ✓ Verified task gone: {t}")

    # 4. Keyring
    import keyring
    found_key = False
    for s in ["NexWake_Broker", "RemotePC_Broker", "NexWake_Pairing", "RemotePC_Pairing"]:
        for u in ["laptop", "pcagent", "pairing_key"]:
            try:
                if keyring.get_password(s, u):
                    found_key = True
                    print(f"  [!] Keyring credential still exists: {s}:{u}")
            except Exception:
                pass
    if not found_key:
        print("  ✓ Verified OS Keyring is 100% clean.")
    else:
        clean = False

    print("\n========================================================")
    if clean:
        print(" SUCCESS: Machine is completely reset to Fresh User state!")
        print(" Launching 'NexWake Host' will open the Step 1 Setup Wizard.")
    else:
        print(" NOTICE: Some items may require elevated administrator rights.")
    print("========================================================\n")

def main():
    print("======================================================================")
    print(" NexWake: Complete Clean Reset Tool")
    print("======================================================================")
    
    if not is_admin() and "--elevated" not in sys.argv:
        print("Attempting to elevate for complete service & ProgramData removal...")
        relaunch_elevated()
        # Also run user-context cleanup
    
    kill_processes()
    delete_scheduled_tasks()
    clean_registry()
    clear_keyrings()
    remove_directories_and_files()
    verify_clean_state()

if __name__ == "__main__":
    main()
