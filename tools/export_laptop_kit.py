#!/usr/bin/env python3
"""
Remote PC: Laptop Kit Packager (tools/export_laptop_kit.py)
Prepares a self-contained folder and ZIP bundle for the laptop.
Extracts ONLY the 'laptop' credentials (never esp32 or pcagent) and bundles
view_status.py, send_wake.py, ca.crt, launchers, and instructions.
"""

import os
import sys
import json
import shutil
import zipfile
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))
PROGRAM_DATA_SECRETS_DIR = Path("C:/ProgramData/NexWake/secrets")
if not PROGRAM_DATA_SECRETS_DIR.exists():
    PROGRAM_DATA_SECRETS_DIR = Path("C:/ProgramData/RemotePC/secrets")
LOCAL_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
if not LOCAL_SECRETS_DIR.exists():
    LOCAL_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets"
REPO_SECRETS_DIR = WORKSPACE_DIR / "secrets"

DESKTOP_DIR = Path(os.path.expanduser("~/Desktop"))
KIT_OUT_DIR = DESKTOP_DIR / "NexWake_LaptopKit"
ZIP_OUT_PATH = DESKTOP_DIR / "NexWake_LaptopKit.zip"

def find_source_secrets():
    candidate_dirs = [PROGRAM_DATA_SECRETS_DIR, LOCAL_SECRETS_DIR, REPO_SECRETS_DIR]
    creds_file = None
    ca_file = None

    for d in candidate_dirs:
        cf = d / "broker_credentials.json"
        if not creds_file and cf.exists():
            creds_file = cf
        caf = d / "ca.crt"
        if not ca_file and caf.exists():
            ca_file = caf

    return creds_file, ca_file

def export_kit(include_legacy_secrets: bool = False, pairing_file: Optional[Path] = None):
    print("=================================================================")
    print(" Remote PC: Exporting Laptop Client Kit")
    print("=================================================================")

    # Clean existing export directory
    if KIT_OUT_DIR.exists():
        shutil.rmtree(KIT_OUT_DIR)
    KIT_OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Creating clean laptop bundle at: {KIT_OUT_DIR}")

    # Bundle connection profile and credentials (legacy mode only; clean release has zero baked secrets)
    if include_legacy_secrets:
        creds_file, ca_file = find_source_secrets()
        if creds_file and ca_file:
            with open(creds_file, "r", encoding="utf-8") as f:
                broker_data = json.load(f)
            laptop_pwd = broker_data.get("users", {}).get("laptop", {}).get("password", "") or broker_data.get("password", "")
            from remotepc.core.pairing import get_or_create_pairing_info
            pairing_key, pw_version = get_or_create_pairing_info()
            isolated_laptop_creds = {
                "host": broker_data.get("host", ""),
                "port": broker_data.get("port", 8883),
                "tls_mode": broker_data.get("tls_mode", "ca"),
                "username": "laptop",
                "password": laptop_pwd,
                "device_id": broker_data.get("device_id", ""),
                "pc_display_name": broker_data.get("pc_display_name", ""),
                "rustdesk_id": broker_data.get("rustdesk_id", ""),
                "pairing_key": pairing_key,
                "pw_version": pw_version
            }
            creds_dst = KIT_OUT_DIR / "laptop_credentials.json"
            with open(creds_dst, "w", encoding="utf-8") as f:
                json.dump(isolated_laptop_creds, f, indent=2)
            shutil.copy2(ca_file, KIT_OUT_DIR / "ca.crt")

            laptop_cfg = {
                "broker_host": broker_data.get("host", ""),
                "broker_port": broker_data.get("port", 8883),
                "tls_mode": broker_data.get("tls_mode", "ca"),
                "ca_cert_path": "ca.crt",
                "device_id": broker_data.get("device_id", ""),
                "pc_display_name": broker_data.get("pc_display_name", ""),
                "wake_timeout_seconds": 180,
                "scale_adaptive": True,
                "display_mode": "match",
                "theme_mode": "light",
                "last_rustdesk_id": broker_data.get("rustdesk_id", ""),
                "pw_version": pw_version
            }
            with open(KIT_OUT_DIR / "laptop_config.json", "w", encoding="utf-8") as f:
                json.dump(laptop_cfg, f, indent=2)
            print("  ✓ Bundled laptop credentials, config, and CA certificate into kit.")
    else:
        print("  ✓ Clean generic release: Zero host credentials or pre-baked configs bundled.")

    # 3. Copy python scripts
    laptop_src_dir = WORKSPACE_DIR / "laptop"
    tools_src_dir = WORKSPACE_DIR / "tools"

    # Prefer updated scripts from tools/
    shutil.copy2(tools_src_dir / "view_status.py", KIT_OUT_DIR / "view_status.py")
    shutil.copy2(tools_src_dir / "send_wake.py", KIT_OUT_DIR / "send_wake.py")
    shutil.copy2(tools_src_dir / "connect.py", KIT_OUT_DIR / "connect.py")
    shutil.copy2(tools_src_dir / "clipboard_helper.py", KIT_OUT_DIR / "clipboard_helper.py")
    shutil.copy2(tools_src_dir / "rustdesk_config.py", KIT_OUT_DIR / "rustdesk_config.py")
    shutil.copy2(tools_src_dir / "save_password.py", KIT_OUT_DIR / "save_password.py")
    if (tools_src_dir / "fix_display.py").exists():
        shutil.copy2(tools_src_dir / "fix_display.py", KIT_OUT_DIR / "fix_display.py")
    if (tools_src_dir / "reset_laptop.py").exists():
        shutil.copy2(tools_src_dir / "reset_laptop.py", KIT_OUT_DIR / "reset_laptop.py")
    print("  ✓ Copied CLI tools and reset utility")

    # 4. Copy requirements and launchers
    shutil.copy2(laptop_src_dir / "requirements.txt", KIT_OUT_DIR / "requirements.txt")
    shutil.copy2(laptop_src_dir / "run_viewer.bat", KIT_OUT_DIR / "run_viewer.bat")
    shutil.copy2(laptop_src_dir / "run_viewer.sh", KIT_OUT_DIR / "run_viewer.sh")
    shutil.copy2(laptop_src_dir / "run_wake.bat", KIT_OUT_DIR / "run_wake.bat")
    shutil.copy2(laptop_src_dir / "run_wake.sh", KIT_OUT_DIR / "run_wake.sh")
    shutil.copy2(laptop_src_dir / "run_connect.bat", KIT_OUT_DIR / "run_connect.bat")
    shutil.copy2(laptop_src_dir / "run_connect.sh", KIT_OUT_DIR / "run_connect.sh")
    shutil.copy2(laptop_src_dir / "run_save_password.bat", KIT_OUT_DIR / "run_save_password.bat")
    shutil.copy2(laptop_src_dir / "run_save_password.sh", KIT_OUT_DIR / "run_save_password.sh")
    shutil.copy2(laptop_src_dir / "run_dashboard.bat", KIT_OUT_DIR / "run_dashboard.bat")
    shutil.copy2(laptop_src_dir / "run_dashboard.sh", KIT_OUT_DIR / "run_dashboard.sh")
    if (WORKSPACE_DIR / "launch_nexwake.bat").exists():
        shutil.copy2(WORKSPACE_DIR / "launch_nexwake.bat", KIT_OUT_DIR / "launch_nexwake.bat")
    if (WORKSPACE_DIR / "NexWake.exe").exists():
        shutil.copy2(WORKSPACE_DIR / "NexWake.exe", KIT_OUT_DIR / "NexWake.exe")
    if (laptop_src_dir / "NexWake.lnk").exists():
        shutil.copy2(laptop_src_dir / "NexWake.lnk", KIT_OUT_DIR / "NexWake.lnk")
    if (laptop_src_dir / "run_fix_display.bat").exists():
        shutil.copy2(laptop_src_dir / "run_fix_display.bat", KIT_OUT_DIR / "run_fix_display.bat")
    if (laptop_src_dir / "reset_laptop.bat").exists():
        shutil.copy2(laptop_src_dir / "reset_laptop.bat", KIT_OUT_DIR / "reset_laptop.bat")
    shutil.copy2(laptop_src_dir / "README.md", KIT_OUT_DIR / "README.txt")

    # Copy icons
    if (WORKSPACE_DIR / "assets" / "icons").exists():
        shutil.copytree(WORKSPACE_DIR / "assets" / "icons", KIT_OUT_DIR / "assets" / "icons", dirs_exist_ok=True)
    print("  ✓ Copied launchers (bat/sh), icons, and requirements.txt")

    # 5. Copy remotepc core and laptop packages
    shutil.copytree(WORKSPACE_DIR / "remotepc", KIT_OUT_DIR / "remotepc", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(WORKSPACE_DIR / "laptop", KIT_OUT_DIR / "laptop", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "rustdesk.exe"))
    print("  ✓ Copied shared core (remotepc/) and GUI application (laptop/)")

    # 6. Bundle verified RustDesk executable (pre-packaged for zero-download laptop use)
    rustdesk_src = laptop_src_dir / "rustdesk.exe"
    if rustdesk_src.exists():
        shutil.copy2(rustdesk_src, KIT_OUT_DIR / "rustdesk.exe")
        print("  ✓ Bundled verified RustDesk executable (rustdesk.exe) directly into kit")

    # 6a. Bundle encrypted pairing profile if available (enables 1-click turnkey pairing)
    p_candidates = [
        pairing_file,
        DESKTOP_DIR / "NexWake_Pairing.remotepc",
        Path.home() / "Desktop" / "NexWake_Pairing.remotepc"
    ]
    for pf in p_candidates:
        if pf and Path(pf).exists():
            shutil.copy2(pf, KIT_OUT_DIR / "NexWake_Pairing.remotepc")
            shutil.copy2(pf, KIT_OUT_DIR / "laptop" / "NexWake_Pairing.remotepc")
            print(f"  ✓ Bundled encrypted pairing profile ({Path(pf).name}) into laptop kit")
            break

    # 6b. Generate manifest.json (SHA-256 hash of every exported file)
    manifest = {
        "version": "1.2.0",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "files": {}
    }
    for file in KIT_OUT_DIR.rglob("*"):
        if file.is_file():
            rel_str = str(file.relative_to(KIT_OUT_DIR)).replace("\\", "/")
            if "credentials" in rel_str or rel_str == "manifest.json":
                continue
            manifest["files"][rel_str] = hashlib.sha256(file.read_bytes()).hexdigest()

    manifest_dst = KIT_OUT_DIR / "manifest.json"
    with open(manifest_dst, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    # Also write into repo root for local checks
    with open(WORKSPACE_DIR / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"  ✓ Generated manifest.json with SHA-256 hashes for {len(manifest['files'])} files")

    # 7. Create ZIP package
    if ZIP_OUT_PATH.exists():
        os.remove(ZIP_OUT_PATH)

    with zipfile.ZipFile(ZIP_OUT_PATH, "w", zipfile.ZIP_DEFLATED) as zipf:
        for file in KIT_OUT_DIR.rglob("*"):
            if file.is_file():
                rel_path = file.relative_to(KIT_OUT_DIR)
                zipf.write(file, arcname=str(rel_path))

    print(f"\n✓ Package created successfully!")
    print(f"  Folder: {KIT_OUT_DIR}")
    print(f"  ZIP:    {ZIP_OUT_PATH}")
    print("=================================================================\n")

if __name__ == "__main__":
    export_kit()
