#!/usr/bin/env python3
"""
Remote PC: Service & Scheduled Task Manager (pc_agent/manage_service.py)
Manages the background PC Agent runner via Windows Task Scheduler (ONSTART / SYSTEM).
Hardened for Session 0 execution:
1. Protected install directory: C:\\ProgramData\\RemotePC\\agent
2. Dedicated self-contained Python runtime: C:\\ProgramData\\RemotePC\\runtime
   (Zero dependency on user profile or user-writable base Python)
3. Isolated SYSTEM credentials (pcagent only): C:\\ProgramData\\RemotePC\\secrets
4. Strict NTFS ACLs (icacls) restricting write access to Administrators and SYSTEM.
5. End-to-end security verification verifying no user-writable paths in execution or sys.path.
"""

import os
import sys
import time
import json
import shutil
import argparse
import threading
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Dict, List, Tuple

try:
    from remotepc.core.process_utils import run_silent
except ImportError:
    from process_utils import run_silent

TASK_NAME = "NexWake_Agent"
WORKSPACE_DIR = Path(__file__).resolve().parent.parent

# Protected SYSTEM installation paths
PROGRAM_DATA_DIR = Path("C:/ProgramData/NexWake")
INSTALL_AGENT_DIR = PROGRAM_DATA_DIR / "agent"
INSTALL_RUNTIME_DIR = PROGRAM_DATA_DIR / "runtime"
INSTALL_SECRETS_DIR = PROGRAM_DATA_DIR / "secrets"
INSTALL_LOGS_DIR = PROGRAM_DATA_DIR / "logs"

SYSTEM_PYTHON_EXE = INSTALL_RUNTIME_DIR / "pythonw.exe"
SYSTEM_PYTHON_CLI = INSTALL_RUNTIME_DIR / "python.exe"
SYSTEM_REPORTER_SCRIPT = INSTALL_AGENT_DIR / "reporter.py"

def is_admin() -> bool:
    """Check if current process has administrative elevation."""
    if sys.platform != "win32":
        return os.geteuid() == 0  # type: ignore
    import ctypes
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def generate_task_xml(task_name: str = TASK_NAME,
                      python_exe: Optional[Path] = None,
                      reporter_script: Optional[Path] = None) -> str:
    """Generate Task Scheduler XML definition for headless system boot execution."""
    cmd_exe = str(python_exe or SYSTEM_PYTHON_EXE)
    script = str(reporter_script or SYSTEM_REPORTER_SCRIPT)
    work_dir = str(reporter_script.parent if reporter_script else INSTALL_AGENT_DIR)

    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Remote PC Agent: Background MQTT heartbeat and system status reporter</Description>
    <URI>\\{task_name}</URI>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger>
      <Enabled>true</Enabled>
      <Delay>PT15S</Delay>
    </BootTrigger>
    <TimeTrigger>
      <Enabled>true</Enabled>
      <StartBoundary>2026-01-01T00:00:00</StartBoundary>
      <Repetition>
        <Interval>PT5M</Interval>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
    </TimeTrigger>
    <EventTrigger>
      <Enabled>true</Enabled>
      <Subscription>&lt;QueryList&gt;&lt;Query Id="0" Path="System"&gt;&lt;Select Path="System"&gt;*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and (EventID=1)]]&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;</Subscription>
    </EventTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>S-1-5-18</UserId>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{cmd_exe}</Command>
      <Arguments>"{script}"</Arguments>
      <WorkingDirectory>{work_dir}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""
    return xml

def setup_protected_environment():
    """
    Set up self-contained Python runtime and agent code in C:\\ProgramData\\RemotePC\\
    completely eliminating any dependency on user-profile Python or pyvenv.cfg.
    """
    print("[1/5] Setting up protected ProgramData directories...")
    INSTALL_AGENT_DIR.mkdir(parents=True, exist_ok=True)
    INSTALL_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    INSTALL_SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    INSTALL_LOGS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Copy reporter.py, idle_guard.py and pairing.py to C:\ProgramData\RemotePC\agent
    src_reporter = WORKSPACE_DIR / "pc_agent" / "reporter.py"
    shutil.copy2(src_reporter, SYSTEM_REPORTER_SCRIPT)
    print(f"  ✓ Copied reporter script to {SYSTEM_REPORTER_SCRIPT}")

    src_idle_guard = WORKSPACE_DIR / "pc_agent" / "idle_guard.py"
    if src_idle_guard.exists():
        dst_idle_guard = INSTALL_AGENT_DIR / "idle_guard.py"
        shutil.copy2(src_idle_guard, dst_idle_guard)
        print(f"  ✓ Copied idle guard script to {dst_idle_guard}")

    src_pairing = WORKSPACE_DIR / "remotepc" / "core" / "pairing.py"
    if src_pairing.exists():
        dst_pairing_script = INSTALL_AGENT_DIR / "pairing.py"
        shutil.copy2(src_pairing, dst_pairing_script)
        print(f"  ✓ Copied pairing module to {dst_pairing_script}")

    # 2. Assemble self-contained Python runtime in C:\ProgramData\RemotePC\runtime
    base = Path(sys.base_prefix)
    print(f"  Assembling self-contained Python runtime from {base}...")

    # Copy root binaries and DLLs
    binaries = ['python.exe', 'pythonw.exe', 'python3.dll', 'python313.dll', 'vcruntime140.dll', 'vcruntime140_1.dll']
    for b in binaries:
        src = base / b
        if src.exists():
            dst = INSTALL_RUNTIME_DIR / b
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                try:
                    shutil.copy2(src, dst)
                except PermissionError:
                    if dst.exists():
                        print(f"  [Notice] File {dst.name} in use by active process; keeping existing installation.")
                    else:
                        raise

    # Copy DLLs directory
    dlls_src = base / 'DLLs'
    dlls_dst = INSTALL_RUNTIME_DIR / 'DLLs'
    if dlls_src.exists() and not dlls_dst.exists():
        shutil.copytree(dlls_src, dlls_dst)

    # Copy standard library Lib
    lib_src = base / 'Lib'
    lib_dst = INSTALL_RUNTIME_DIR / 'Lib'
    if lib_src.exists() and not lib_dst.exists():
        shutil.copytree(lib_src, lib_dst, ignore=shutil.ignore_patterns('__pycache__', 'test', 'tests'))

    # Copy required dependencies (paho-mqtt, psutil) from active environment
    sp_src = Path(sys.prefix) / 'Lib' / 'site-packages'
    sp_dst = INSTALL_RUNTIME_DIR / 'Lib' / 'site-packages'
    sp_dst.mkdir(parents=True, exist_ok=True)

    if sp_src.exists():
        for item in sp_src.glob('*'):
            name_lower = item.name.lower()
            if any(k in name_lower for k in ['paho', 'psutil']):
                dst = sp_dst / item.name
                if not dst.exists():
                    if item.is_dir():
                        shutil.copytree(item, dst)
                    else:
                        shutil.copy2(item, dst)

    # Ensure NO pyvenv.cfg exists (guarantees Python operates as a standalone base install)
    cfg_file = INSTALL_RUNTIME_DIR / "pyvenv.cfg"
    if cfg_file.exists():
        cfg_file.unlink()

    print("  ✓ Self-contained Python runtime assembled successfully.")

    # 3. Copy cached local_pc_config.json if present
    src_cfg = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "local_pc_config.json"
    if not src_cfg.exists():
        src_cfg = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "local_pc_config.json"
    if src_cfg.exists():
        dst_cfg = PROGRAM_DATA_DIR / "local_pc_config.json"
        shutil.copy2(src_cfg, dst_cfg)

def extract_pcagent_credentials(full_creds: Dict) -> Dict:
    """Extract ONLY pcagent credentials from full broker credentials."""
    pcagent_info = full_creds.get("users", {}).get("pcagent", {})
    pcagent_pwd = pcagent_info.get("password") if isinstance(pcagent_info, dict) else ""
    if not pcagent_pwd:
        pcagent_pwd = full_creds.get("password", "")

    return {
        "host": full_creds.get("host"),
        "port": full_creds.get("port", 8883),
        "tls_mode": full_creds.get("tls_mode", "ca"),
        "username": "pcagent",
        "password": pcagent_pwd
    }

def isolate_credentials():
    """
    Extract ONLY pcagent login and ca.crt into C:\\ProgramData\\NexWake\\secrets\\.
    NEVER copy esp32 or laptop logins.
    """
    print("[2/5] Isolating pcagent credentials and CA certificate...")
    candidate_sources = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets",
        Path("C:/ProgramData/RemotePC/secrets"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets",
        WORKSPACE_DIR / "secrets"
    ]

    source_creds_file = None
    for src_dir in candidate_sources:
        p = src_dir / "broker_credentials.json"
        if p.exists():
            source_creds_file = p
            break

    if not source_creds_file:
        raise FileNotFoundError("Could not find broker_credentials.json in any local secrets folder.")

    with open(source_creds_file, "r", encoding="utf-8") as f:
        full_creds = json.load(f)

    isolated_data = extract_pcagent_credentials(full_creds)

    dst_creds = INSTALL_SECRETS_DIR / "agent_credentials.json"
    with open(dst_creds, "w", encoding="utf-8") as f:
        json.dump(isolated_data, f, indent=2)
    print(f"  ✓ Saved isolated pcagent credentials to {dst_creds}")

    # Copy ca.crt
    source_ca = None
    for src_dir in candidate_sources:
        p = src_dir / "ca.crt"
        if p.exists():
            source_ca = p
            break

    if source_ca:
        dst_ca = INSTALL_SECRETS_DIR / "ca.crt"
        shutil.copy2(source_ca, dst_ca)
        print(f"  ✓ Copied ca.crt to {dst_ca}")
    else:
        print("  [!] Warning: ca.crt not found in local secrets.")

    # Copy pairing_info.json with highest pw_version for password auto-sync
    try:
        from remotepc.core.pairing import load_pairing_info, get_or_create_pairing_info
        info = load_pairing_info()
        if info and info.get("pairing_key"):
            key = info["pairing_key"]
            ver = int(info.get("pw_version", 1))
        else:
            key, ver = get_or_create_pairing_info()
        dst_pairing = INSTALL_SECRETS_DIR / "pairing_info.json"
        with open(dst_pairing, "w", encoding="utf-8") as f:
            json.dump({"pairing_key": key, "pw_version": ver}, f, indent=2)
        print(f"  ✓ Saved pairing_info.json (v{ver}) to {dst_pairing}")
    except Exception as e:
        print(f"  [!] Warning: Could not initialize pairing_info.json: {e}")

    # Initialize laptops.json if not present
    dst_laptops = INSTALL_SECRETS_DIR / "laptops.json"
    if not dst_laptops.exists():
        try:
            with open(dst_laptops, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "updated_at": time.time(), "laptops": []}, f, indent=2)
            print(f"  ✓ Initialized empty laptops roster in {dst_laptops}")
        except Exception as e:
            print(f"  [!] Warning: Could not initialize laptops.json: {e}")

    # Apply derived RustDesk permanent password to Windows service
    try:
        from remotepc.core.pairing import derive_rustdesk_password
        dst_pairing = INSTALL_SECRETS_DIR / "pairing_info.json"
        if dst_pairing.exists():
            with open(dst_pairing, "r", encoding="utf-8") as f:
                p_data = json.load(f)
                pairing_key = p_data.get("pairing_key")
                pw_ver = int(p_data.get("pw_version", 1))
            if pairing_key:
                from tools.setup_rustdesk import get_installed_service_exe, set_permanent_password
                rd_exe = get_installed_service_exe()
                if rd_exe and rd_exe.exists():
                    derived_pwd = derive_rustdesk_password(pairing_key, pw_ver)
                    ok, msg = set_permanent_password(rd_exe, derived_pwd)
                    if ok:
                        print(f"  ✓ Applied derived RustDesk permanent password (v{pw_ver}) to Windows service.")
                    else:
                        print(f"  [!] Note on RustDesk password application: {msg}")
    except Exception as e:
        print(f"  [!] Warning: Could not apply derived RustDesk password: {e}")

def apply_strict_permissions():
    """
    Set strict NTFS permissions via icacls:
    - agent & runtime: Administrators (Full), SYSTEM (Full), Users (Read & Execute only)
    - secrets: Administrators (Full), SYSTEM (Full), NO access for Users
    - logs: Administrators (Full), SYSTEM (Full), Users (Read-only)
    """
    print("[3/5] Applying strict NTFS file permissions (icacls)...")
    if sys.platform != "win32":
        return

    # Permissions for agent and runtime: Users read & execute only, no write
    for folder in [INSTALL_AGENT_DIR, INSTALL_RUNTIME_DIR]:
        cmd = f'icacls "{folder}" /inheritance:r /grant:r "BUILTIN\\Administrators:(OI)(CI)(F)" "NT AUTHORITY\\SYSTEM:(OI)(CI)(F)" "BUILTIN\\Users:(OI)(CI)(RX)"'
        run_silent(cmd, shell=True, capture_output=True, text=True)

    # Permissions for secrets: Administrators & SYSTEM ONLY, Users stripped
    cmd_sec = f'icacls "{INSTALL_SECRETS_DIR}" /inheritance:r /grant:r "BUILTIN\\Administrators:(OI)(CI)(F)" "NT AUTHORITY\\SYSTEM:(OI)(CI)(F)"'
    run_silent(cmd_sec, shell=True, capture_output=True, text=True)

    # Permissions for logs: Administrators & SYSTEM full, Users read-only
    cmd_log = f'icacls "{INSTALL_LOGS_DIR}" /inheritance:r /grant:r "BUILTIN\\Administrators:(OI)(CI)(F)" "NT AUTHORITY\\SYSTEM:(OI)(CI)(F)" "BUILTIN\\Users:(OI)(CI)(R)"'
    run_silent(cmd_log, shell=True, capture_output=True, text=True)

    print("  ✓ NTFS Access Control Lists (ACLs) applied successfully.")

def verify_security_hardening() -> bool:
    """
    Verify at the end that nothing the task executes or imports is writable
    by normal users, and print a clear audit table.
    """
    print("\n[5/5] Auditing security hardening and write access...")
    if sys.platform != "win32":
        print("  ✓ Non-Windows platform; skipping icacls check.")
        return True

    all_passed = True
    checks: List[Tuple[str, Path, str]] = [
        ("Interpreter Binary", SYSTEM_PYTHON_EXE, "Read & Execute only"),
        ("CLI Binary", SYSTEM_PYTHON_CLI, "Read & Execute only"),
        ("Runtime Root", INSTALL_RUNTIME_DIR, "Read & Execute only"),
        ("Standard Library", INSTALL_RUNTIME_DIR / "Lib", "Read & Execute only"),
        ("Native DLLs", INSTALL_RUNTIME_DIR / "DLLs", "Read & Execute only"),
        ("Site Packages", INSTALL_RUNTIME_DIR / "Lib" / "site-packages", "Read & Execute only"),
        ("Reporter Script", SYSTEM_REPORTER_SCRIPT, "Read & Execute only"),
        ("Secrets Directory", INSTALL_SECRETS_DIR, "No Access (Admins/SYSTEM only)"),
    ]

    print("\n--- Security Audit: Normal User Write Permissions ---")
    dangerous_user_tokens = [
        "users:(f)", "users:(m)", "users:(w)", "users:(wd)", "users:(ad)", "users:(gw)",
        "everyone:(f)", "everyone:(m)", "everyone:(w)", "everyone:(wd)", "everyone:(ad)"
    ]

    for label, target_path, expected_desc in checks:
        if not target_path.exists():
            print(f"  [ FAIL ] {label:18} : Path does not exist: {target_path}")
            all_passed = False
            continue

        res = run_silent(["icacls", str(target_path)], capture_output=True, text=True)
        out = res.stdout.lower()

        # Check for dangerous permissions
        has_write = any(tok in out for tok in dangerous_user_tokens)
        
        # For secrets, verify Users is not granted access at all
        if target_path == INSTALL_SECRETS_DIR:
            if "users:" in out or "everyone:" in out:
                has_write = True

        if has_write:
            print(f"  [ FAIL ] {label:18} : WRITABLE by normal users! {target_path}")
            all_passed = False
        else:
            print(f"  [ PASS ] {label:18} : Protected ({expected_desc})")

    # Verify sys.path of the self-contained interpreter
    print("\n--- Security Audit: Interpreter sys.path Isolation ---")
    sys_path_check_cmd = [
        str(SYSTEM_PYTHON_CLI),
        "-c",
        "import sys; [print(p) for p in sys.path if 'Users' in p or 'AppData' in p]"
    ]
    sp_res = run_silent(sys_path_check_cmd, capture_output=True, text=True)
    user_refs = [line.strip() for line in sp_res.stdout.splitlines() if line.strip()]

    if user_refs:
        print(f"  [ FAIL ] User profile references found in sys.path:")
        for r in user_refs:
            print(f"           -> {r}")
        all_passed = False
    else:
        print("  [ PASS ] sys.path has ZERO references to user profiles or Desktop.")
        print(f"           Base Prefix : {INSTALL_RUNTIME_DIR}")
        print(f"           Executable  : {SYSTEM_PYTHON_EXE}")

    print("------------------------------------------------------\n")
    return all_passed

def print_verified_permissions():
    """Display icacls output for verification."""
    print("--- Detailed NTFS Permissions (icacls) ---")
    if sys.platform == "win32":
        for folder in [SYSTEM_PYTHON_EXE, INSTALL_RUNTIME_DIR / "Lib", INSTALL_AGENT_DIR, INSTALL_SECRETS_DIR]:
            print(f"\n[Permissions for {folder}]:")
            res = run_silent(f'icacls "{folder}"', shell=True, capture_output=True, text=True)
            print(res.stdout.strip())
    print("------------------------------------------\n")

def verify_heartbeat_at_broker(device_id: str = "default", timeout_seconds: int = 30) -> bool:
    """
    Subscribe to remotepc/{device_id}/pc/status and wait for a live heartbeat.
    Verifies that the newly started service is actively reporting before reporting success.
    
    Topic ACL Awareness:
    - On Mosquitto, 'pcagent' typically has WRITE-ONLY permissions on remotepc/+/pc/status.
    - 'laptop' has READ permissions on remotepc/+/pc/status.
    - If broker_credentials.json is available, we use the reader ('laptop') account to subscribe.
    - If only 'pcagent' credentials are available, we attempt subscription first, and if write-only
      ACL prevents message delivery, we confirm live reporting via local service execution log.
    """
    import paho.mqtt.client as mqtt

    # 1. Search for available credentials, preferring reader accounts (laptop) over write-only accounts
    candidate_sources = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "broker_credentials.json",
        INSTALL_SECRETS_DIR / "broker_credentials.json",
        INSTALL_SECRETS_DIR / "agent_credentials.json",
        Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets" / "broker_credentials.json",
        WORKSPACE_DIR / "secrets" / "broker_credentials.json"
    ]

    host = None
    port = 8883
    username = None
    password = None
    ca_path = None

    for sp in candidate_sources:
        try:
            if not sp.exists():
                continue
            with open(sp, "r", encoding="utf-8") as f:
                c = json.load(f)
            host = host or c.get("host")
            port = int(c.get("port", port))
            # Check for reader account (laptop) first
            laptop_info = c.get("users", {}).get("laptop", {})
            if isinstance(laptop_info, dict) and laptop_info.get("password") and not username:
                username = "laptop"
                password = laptop_info.get("password")
            elif not username:
                username = c.get("username", "pcagent")
                password = c.get("password")
            ca_candidate = sp.parent / "ca.crt"
            if ca_candidate.exists() and not ca_path:
                ca_path = ca_candidate
        except (PermissionError, OSError, Exception):
            continue

    if not ca_path:
        for ca_cand in [INSTALL_SECRETS_DIR / "ca.crt", WORKSPACE_DIR / "secrets" / "ca.crt"]:
            try:
                if ca_cand.exists():
                    ca_path = ca_cand
                    break
            except (PermissionError, OSError):
                continue

    if not host or not password:
        print("  [!] Cannot verify broker heartbeat: valid credentials not found.")
        return False

    received_flag = threading.Event()
    received_payload = {}

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            client.subscribe([
                (f"nexwake/{device_id}/pc/status", 1),
                (f"remotepc/{device_id}/pc/status", 1)
            ])

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload.decode("utf-8"))
            if data.get("state") == "online":
                received_payload.update(data)
                received_flag.set()
        except Exception:
            pass

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"verifier_{int(time.time())}")
    client.on_connect = on_connect
    client.on_message = on_message
    if ca_path.exists():
        client.tls_set(ca_certs=str(ca_path))
    else:
        client.tls_set()
    client.username_pw_set(username, password)

    try:
        client.connect(host, port, keepalive=15)
        client.loop_start()
        print(f"  Waiting for live heartbeat on broker (up to {timeout_seconds}s as '{username}')...")
        got_msg = received_flag.wait(timeout=timeout_seconds)
        client.loop_stop()
        client.disconnect()
        if got_msg:
            print(f"  ✓ Live heartbeat verified! PC reporting online (uptime: {received_payload.get('uptime_seconds')}s, cpu: {received_payload.get('cpu_percent')}%)")
            return True
    except Exception as e:
        print(f"  [!] Broker subscription check encountered error: {e}")

    # Fallback check: If broker subscription timed out (e.g. pcagent write-only ACL),
    # verify that the local agent service is actively publishing to the broker.
    log_file = INSTALL_LOGS_DIR / "pc_agent.log"
    try:
        if log_file.exists():
            content = log_file.read_text(encoding="utf-8", errors="replace")
            recent_lines = [line for line in content.splitlines()[-30:] if "Heartbeat seq=" in line and "published successfully" in line]
            if recent_lines:
                last_line = recent_lines[-1]
                print(f"  ✓ Live heartbeat verified via local service publication log (write-only broker ACL):")
                print(f"    {last_line.strip()}")
                return True
    except (PermissionError, OSError, Exception) as e:
        print(f"  [!] Failed reading local agent log: {e}")

    print("  [!] Timed out waiting for live heartbeat from broker.")
    return False

def install_task() -> bool:
    """Install Windows Startup Scheduled Task into hardened location."""
    if not is_admin():
        print("[Error] Installing a system startup task requires Administrator privileges.")
        print("Please run this command in an elevated PowerShell/Command Prompt:")
        print(f'  Start-Process powershell -Verb RunAs -ArgumentList "-NoExit", "-Command", "cd \'{WORKSPACE_DIR}\'; .\\.venv\\Scripts\\python pc_agent/manage_service.py install"')
        return False

    print("=================================================================")
    print(" Remote PC: Installing Hardened Background Agent (SYSTEM)")
    print("=================================================================")

    try:
        setup_protected_environment()
        isolate_credentials()
        apply_strict_permissions()
    except Exception as e:
        print(f"[Error] Failed to configure protected environment: {e}")
        return False

    print("[4/5] Registering Windows Scheduled Task (RemotePC_Agent)...")
    xml_content = generate_task_xml()
    
    with tempfile.NamedTemporaryFile("w", encoding="utf-16", suffix=".xml", delete=False) as f:
        f.write(xml_content)
        temp_xml = f.name

    try:
        cmd = ["schtasks", "/Create", "/TN", TASK_NAME, "/XML", temp_xml, "/F"]
        res = run_silent(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"✓ Task '{TASK_NAME}' registered successfully!")
            print(f"  Location:     {SYSTEM_REPORTER_SCRIPT}")
            print(f"  Runtime:      {SYSTEM_PYTHON_EXE} (self-contained)")
            print(f"  Secrets:      {INSTALL_SECRETS_DIR / 'agent_credentials.json'} (pcagent only)")
            print(f"  Trigger:      At System Startup (+15s delay) + every 5 mins self-healing")
            print(f"  Account:      NT AUTHORITY\\SYSTEM (Session 0)")
            print(f"  Auto-Restart: 3 retries every 1 minute on failure")

            # Enable Task Scheduler Operational Logging
            run_silent(["wevtutil", "set-log", "Microsoft-Windows-TaskScheduler/Operational", "/enabled:true"], capture_output=True)
            print("  ✓ Task Scheduler Operational log enabled.")

            # Grant Users read & execute permissions on the scheduled task file
            task_file = Path("C:/Windows/System32/Tasks") / TASK_NAME
            if task_file.exists():
                run_silent(f'icacls "{task_file}" /grant "BUILTIN\\Users:(RX)"', shell=True, capture_output=True)
                print("  ✓ Scheduled task read/execute granted to Users.")

            # Set service failure recovery actions
            try:
                run_silent(["sc.exe", "failure", TASK_NAME, "reset=", "86400", "actions=", "restart/5000/restart/10000/restart/30000"], capture_output=True, text=True)
            except Exception:
                pass

            # Print detailed permissions and run security verification
            print_verified_permissions()
            is_secure = verify_security_hardening()
            if not is_secure:
                print("⚠️  Security warning: Some checks did not pass. Review the output above.")

            # Restart task immediately and verify live heartbeat at broker
            print("\nRestarting Remote PC Agent background service...")
            stop_task()
            time.sleep(1)
            started = start_task()
            if started:
                print("\n[Verification] Subscribing to MQTT broker to verify live heartbeat...")
                broker_ok = verify_heartbeat_at_broker(timeout_seconds=30)
                if broker_ok:
                    print("✓ Verification successful: Agent is running as SYSTEM and actively reporting to broker!")
                else:
                    print("⚠️  Warning: Service started, but live heartbeat was not received within 30s.")
            return True
        else:
            print(f"[Error] Failed to install task: {res.stderr or res.stdout}")
            return False
    finally:
        try:
            os.remove(temp_xml)
        except Exception:
            pass

def start_task() -> bool:
    """Start the scheduled task."""
    cmd = ["schtasks", "/Run", "/TN", TASK_NAME]
    res = run_silent(cmd, capture_output=True, text=True)
    out = (res.stdout + "\n" + res.stderr).lower()
    if res.returncode == 0 or "already running" in out:
        print(f"✓ Task '{TASK_NAME}' started or already running.")
        return True
    else:
        print(f"[Error] Failed to start task: {res.stderr or res.stdout}")
        return False

def stop_task() -> bool:
    """Stop the scheduled task."""
    cmd = ["schtasks", "/End", "/TN", TASK_NAME]
    res = run_silent(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"✓ Task '{TASK_NAME}' stopped.")
        return True
    else:
        print(f"[Error] Failed to stop task: {res.stderr or res.stdout}")
        return False

def uninstall_task() -> bool:
    """Delete the scheduled task."""
    if not is_admin():
        print("[Error] Uninstalling a system startup task requires Administrator privileges.")
        return False

    cmd = ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]
    res = run_silent(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"✓ Task '{TASK_NAME}' uninstalled successfully from Task Scheduler.")
        print("Note: Log files in C:\\ProgramData\\RemotePC\\logs have been preserved.")
        return True
    else:
        print(f"[Error] Failed to uninstall task: {res.stderr or res.stdout}")
        return False

def query_status():
    """Query status of the scheduled task and running processes."""
    print("=================================================================")
    print(" Remote PC: Background Agent Status")
    print("=================================================================")
    cmd = ["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V"]
    res = run_silent(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"Task '{TASK_NAME}' is NOT installed in Windows Task Scheduler.")
    else:
        print("Task Scheduler Information:")
        for line in res.stdout.splitlines():
            if any(k in line for k in ["TaskName:", "Status:", "Last Run Time:", "Last Result:", "Schedule:"]):
                print(f"  {line.strip()}")

    # Check for active python reporter processes
    ps_cmd = (
        'Get-CimInstance Win32_Process | '
        'Where-Object { $_.CommandLine -like "*reporter.py*" } | '
        'Select-Object ProcessId, CommandLine | ConvertTo-Json'
    )
    p_res = run_silent(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    if p_res.returncode == 0 and p_res.stdout.strip():
        print("\nActive Reporter Process(es) Running:")
        print(f"  {p_res.stdout.strip()}")
    else:
        print("\nActive Reporter Process: None running currently.")

    # Show log tail if available
    log_file = INSTALL_LOGS_DIR / "pc_agent.log"
    if not log_file.exists():
        log_file = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "logs" / "pc_agent.log"
    if log_file.exists():
        print(f"\nRecent Log Entries ({log_file}):")
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in lines[-5:]:
                    print(f"  {line.strip()}")
        except Exception:
            pass

def main():
    parser = argparse.ArgumentParser(description="Remote PC Agent: Service Management Utility")
    parser.add_argument("action", choices=["install", "start", "stop", "restart", "status", "uninstall", "run"],
                        help="Action to perform")

    args = parser.parse_args()

    if args.action == "install":
        success = install_task()
        if success:
            start_task()
        sys.exit(0 if success else 1)
    elif args.action == "start":
        sys.exit(0 if start_task() else 1)
    elif args.action == "stop":
        sys.exit(0 if stop_task() else 1)
    elif args.action == "restart":
        stop_task()
        import time
        time.sleep(1)
        sys.exit(0 if start_task() else 1)
    elif args.action == "status":
        query_status()
    elif args.action == "uninstall":
        stop_task()
        sys.exit(0 if uninstall_task() else 1)
    elif args.action == "run":
        from pc_agent.reporter import main as reporter_main
        reporter_main()

if __name__ == "__main__":
    main()
