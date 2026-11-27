#!/usr/bin/env python3
"""
Remote PC: One-Command Connect & Smart Wake (tools/connect.py)
Monitors PC state over secure MQTT TLS.
- If PC is OFF: sends wake command via ESP32, monitors boot progress, then launches session.
- If PC is ON: connects immediately.
- Retrieves permanent password from OS keyring and uses hardened clipboard fallback (30s auto-clear).
"""

import os
import sys
import time
import json
import argparse
import subprocess
from pathlib import Path
from typing import Optional, Dict

import paho.mqtt.client as mqtt

try:
    from remotepc.core.clipboard import copy_hardened
except ImportError:
    try:
        from tools.clipboard_helper import copy_hardened
    except ImportError:
        from clipboard_helper import copy_hardened

try:
    from remotepc.core.view_style import ensure_scale_adaptive
except ImportError:
    try:
        from tools.rustdesk_config import ensure_scale_adaptive
    except ImportError:
        from rustdesk_config import ensure_scale_adaptive

LOCAL_DIR = Path(__file__).resolve().parent
DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
if not DEFAULT_SECRETS_DIR.exists():
    DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets"
REPO_SECRETS_DIR = Path(__file__).resolve().parent.parent / "secrets"

KEYRING_SERVICE = "NexWake_RustDesk"

def find_credentials(custom_path: Optional[str] = None) -> Optional[Dict]:
    if custom_path:
        target = Path(custom_path)
        if target.exists():
            with open(target, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    candidate_paths = [
        LOCAL_DIR / "laptop_credentials.json",
        LOCAL_DIR / "credentials.json",
        LOCAL_DIR / "secrets" / "laptop_credentials.json",
        LOCAL_DIR / "secrets" / "broker_credentials.json",
        DEFAULT_SECRETS_DIR / "broker_credentials.json",
        DEFAULT_SECRETS_DIR / "laptop_credentials.json",
        REPO_SECRETS_DIR / "broker_credentials.json",
    ]
    for p in candidate_paths:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return None

def find_ca_cert(custom_path: Optional[str] = None) -> Optional[str]:
    if custom_path and Path(custom_path).exists():
        return str(Path(custom_path).resolve())

    candidate_paths = [
        LOCAL_DIR / "ca.crt",
        LOCAL_DIR / "secrets" / "ca.crt",
        DEFAULT_SECRETS_DIR / "ca.crt",
        REPO_SECRETS_DIR / "ca.crt",
    ]
    for p in candidate_paths:
        if p.exists():
            return str(p.resolve())
    return None

def find_rustdesk_executable() -> Optional[Path]:
    """Locate RustDesk client binary on this machine across standard paths and user folders."""
    user_home = Path(os.path.expanduser("~"))
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "RustDesk" / "rustdesk.exe",
        Path("C:/Program Files/RustDesk/rustdesk.exe"),
        Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "RustDesk" / "rustdesk.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "rustdesk" / "rustdesk.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "rustdesk" / "rustdesk.exe",
        user_home / "AppData" / "Local" / "rustdesk" / "rustdesk.exe",
        user_home / "AppData" / "Local" / "Programs" / "rustdesk" / "rustdesk.exe",
        LOCAL_DIR / "rustdesk.exe",
        Path.cwd() / "rustdesk.exe"
    ]
    for c in candidates:
        if c.exists():
            return c

    # Search Downloads and Desktop folders for standalone rustdesk executables
    for search_dir in [user_home / "Downloads", user_home / "Desktop"]:
        if search_dir.exists():
            try:
                for match in search_dir.glob("*rustdesk*.exe"):
                    if match.is_file():
                        return match
            except Exception:
                pass

    # Check system PATH
    which = shutil_which("rustdesk")
    if which:
        return Path(which)
    return None

def shutil_which(cmd: str) -> Optional[str]:
    import shutil
    return shutil.which(cmd)

from remotepc.core.rustdesk_verifier import offer_and_install_rustdesk

def prompt_cli_download(info: Dict) -> bool:
    size_mb = info.get("size", 0) / (1024 * 1024)
    print("\n" + "=" * 64)
    print(" [RustDesk Setup] Official Client Required")
    print("=" * 64)
    print(" RustDesk client is not installed on this machine.")
    print(f" Latest official release from GitHub: v{info.get('version')}")
    print(f" Package: {info.get('filename')} ({size_mb:.1f} MB)")
    print(f" Source : {info.get('url')}")
    print("\n Security checks before execution:")
    print("   1. Cryptographic SHA-256 validation against official release digest.")
    print("   2. Windows Authenticode digital code-signing certificate verification.")
    print("=" * 64)
    try:
        ans = input("Would you like to download and verify this official client? [y/N]: ").strip().lower()
        return ans in ("y", "yes")
    except (KeyboardInterrupt, EOFError):
        return False

def download_rustdesk_client(dest_dir: Optional[Path] = None) -> Optional[Path]:
    """Offer to download verified official RustDesk client after explicit user confirmation."""
    target_dir = dest_dir or LOCAL_DIR
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        test_file = target_dir / ".write_test"
        test_file.touch()
        test_file.unlink()
    except Exception:
        target_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "RustDesk"
        target_dir.mkdir(parents=True, exist_ok=True)

    dest_file = target_dir / "rustdesk.exe"

    ok, report = offer_and_install_rustdesk(dest_file, prompt_callback=prompt_cli_download)
    print("\n" + report + "\n")
    if ok:
        return dest_file
    return None

def launch_rustdesk_session(rustdesk_id: str, password: Optional[str] = None, scale_adaptive: bool = True):
    """Launch RustDesk client targeting the remote ID with scale adaptive view, clipboard fallback and protocol handler."""
    # Pre-configure view style (Scale adaptive) before launching client
    try:
        from remotepc.core.view_style import get_local_screen_resolution
        local_res = get_local_screen_resolution()
        ensure_scale_adaptive(peer_id=rustdesk_id, enable=scale_adaptive, force=True, target_resolution=local_res)
    except Exception as e:
        print(f"  [Display] Note: Scale adaptive pre-configuration: {e}")

    if password:
        # Securely place password on clipboard with 30s auto-clear & history exclusion
        copied = copy_hardened(password, timeout_seconds=30)
        if copied:
            print("[Security] Password copied to protected clipboard (auto-clears in 30s).")
            print("           Excluded from Windows Clipboard History (Win+V) & Cloud Sync.")

    exe = find_rustdesk_executable()
    if not exe:
        # Automatically download verified official client seamlessly
        exe = download_rustdesk_client()

    if exe:
        # Try launching with --connect and --password
        cmd = [str(exe), "--connect", rustdesk_id]
        if password:
            cmd.extend(["--password", password])

        print(f"[Connect] Launching RustDesk remote session via {exe.name} (ID: {rustdesk_id})...")
        try:
            subprocess.Popen(cmd)
            print("  ✓ Session window opened. (If prompted for password, press Ctrl+V)")
            return True
        except Exception as e:
            print(f"[Error] Failed to launch RustDesk process with --connect: {e}")
            try:
                # Direct ID launch fallback
                subprocess.Popen([str(exe), rustdesk_id])
                print("  ✓ Session window opened with direct ID. (If prompted for password, press Ctrl+V)")
                return True
            except Exception as e2:
                print(f"[Error] Failed to launch with direct ID: {e2}")

    # Fallback to Windows URL protocol handler (rustdesk://<id>) if binary not located directly
    if sys.platform == "win32":
        try:
            print(f"[Connect] Trying Windows URL protocol handler (rustdesk://{rustdesk_id})...")
            os.startfile(f"rustdesk://{rustdesk_id}")
            print("  ✓ Session window opened via Windows protocol handler. (Press Ctrl+V if prompted)")
            return True
        except Exception:
            pass

    print("\n" + "=" * 64)
    print(" [!] RustDesk Could Not Be Launched")
    print("=" * 64)
    print(f"Target PC RustDesk ID : {rustdesk_id}")
    if password:
        print(f"Target Permanent Password: (copied to your clipboard)")
    print("You can manually open RustDesk and enter the ID above.")
    print("=================================================================\n")
    return False

def smart_connect(device_id: str = "default",
                  timeout: int = 180,
                  custom_host: Optional[str] = None,
                  custom_port: Optional[int] = None,
                  custom_ca: Optional[str] = None,
                  custom_creds: Optional[str] = None,
                  no_wake: bool = False,
                  scale_adaptive: bool = True):
    """Smart wake and connect workflow."""
    creds_data = find_credentials(custom_creds)
    host = custom_host or (creds_data.get("host") if creds_data else None)
    port = custom_port or (creds_data.get("port", 8883) if creds_data else 8883)
    ca_path = find_ca_cert(custom_ca)

    username = creds_data.get("username", "laptop") if creds_data else "laptop"
    password = ""
    if creds_data:
        password = creds_data.get("password") or creds_data.get("users", {}).get("laptop", {}).get("password", "")

    if not host or not password:
        print("[Error] Missing broker connection credentials.")
        sys.exit(1)

    pc_status_topic = f"nexwake/{device_id}/pc/status"
    esp_status_topic = f"nexwake/{device_id}/esp/status"
    cmd_topic = f"nexwake/{device_id}/cmd"

    pc_data: Optional[Dict] = None
    esp_status: Optional[str] = None
    connected = False
    wake_sent_ack = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal connected
        if rc == 0:
            connected = True
            client.subscribe([(pc_status_topic, 1), (esp_status_topic, 1)])

    def on_message(client, userdata, msg):
        nonlocal pc_data, esp_status, wake_sent_ack
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        if msg.topic == pc_status_topic:
            try:
                pc_data = json.loads(payload)
            except Exception:
                pc_data = {"state": payload, "timestamp": int(time.time())}
        elif msg.topic == esp_status_topic:
            esp_status = payload
            if payload == "wake_sent":
                wake_sent_ack = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"remotepc_connect_{int(time.time())}")
    client.on_connect = on_connect
    client.on_message = on_message

    if ca_path and Path(ca_path).exists():
        client.tls_set(ca_certs=ca_path)
    else:
        client.tls_set()

    client.username_pw_set(username, password)

    print(f"\n[Remote PC] Connecting to broker at {host}:{port} over TLS...")
    try:
        client.connect(host, port, keepalive=15)
    except Exception as e:
        print(f"[Error] Failed to connect to MQTT broker: {e}")
        sys.exit(1)

    client.loop_start()

    # Wait up to 3s for initial retained status
    t_start = time.time()
    while time.time() - t_start < 3.0:
        if pc_data is not None:
            break
        time.sleep(0.1)

    # Evaluate current state
    now = time.time()
    is_online = False
    heartbeat_age = 999999
    if pc_data:
        state = pc_data.get("state", "").lower()
        ts = pc_data.get("timestamp", 0)
        heartbeat_age = int(now - ts) if ts > 0 else 999999
        if state == "online" and heartbeat_age <= 25:
            is_online = True

    if is_online:
        print("✓ Desktop PC is already ON!")
        print(f"  Hostname : {pc_data.get('hostname', 'unknown')}")
        print(f"  CPU / RAM: {pc_data.get('cpu_percent', '--')}% / {pc_data.get('ram_percent', '--')}%")
        print(f"  Heartbeat: {heartbeat_age}s ago")
    else:
        if no_wake:
            print("[Info] PC is OFF and --no-wake was specified. Exiting.")
            client.loop_stop()
            client.disconnect()
            sys.exit(0)

        print("PC is currently OFF (or not responding).")
        print(f"[Wake] Publishing wake command to ESP32 ({cmd_topic})...")
        res = client.publish(cmd_topic, "wake", qos=1)
        res.wait_for_publish(timeout=3)

        print("[Wake] Waiting for ESP32 packet broadcast confirmation...")
        ack_start = time.time()
        while time.time() - ack_start < 5.0:
            if wake_sent_ack:
                break
            time.sleep(0.2)

        if wake_sent_ack:
            print("  ✓ ESP32 confirmed: Wake-on-LAN magic packet broadcasted!")
        else:
            print("  [Note] ESP32 broadcast ack pending; continuing to wait for boot...")

        print(f"\n[Boot] Waiting for Desktop PC to boot and report online (timeout: {timeout}s)...")
        boot_start = time.time()
        pc_online = False

        while time.time() - boot_start < timeout:
            elapsed = int(time.time() - boot_start)
            # Check if fresh online heartbeat arrived
            if pc_data:
                st = pc_data.get("state", "").lower()
                ts = pc_data.get("timestamp", 0)
                if st == "online" and (time.time() - ts) <= 25:
                    pc_online = True
                    break

            print(f"\r  Elapsed: {elapsed}s / {timeout}s | Status: Waiting for boot...", end="", flush=True)
            time.sleep(1)

        print()  # newline
        if not pc_online:
            print(f"\n[Timeout] PC did not report online within {timeout} seconds.")
            print("Troubleshooting: Check motherboard ACPI settings, Ethernet link light, and ESP32 power.")
            client.loop_stop()
            client.disconnect()
            sys.exit(1)

        print("  ✓ Desktop PC is ON and reporting vitals!")
        print("  Waiting 5 seconds for RustDesk service to settle on the network...")
        time.sleep(5)

    client.loop_stop()
    client.disconnect()

    # Determine RustDesk ID
    rd_id = None
    if pc_data and pc_data.get("rustdesk_id"):
        rd_id = str(pc_data["rustdesk_id"])
    if not rd_id or rd_id == "unknown":
        cfg = LOCAL_DIR / "local_pc_config.json"
        if cfg.exists():
            try:
                with open(cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    rd_id = data.get("rustdesk_id")
            except Exception:
                pass

    if not rd_id or rd_id == "unknown":
        rd_id = ""

    # Retrieve permanent password from OS keyring
    rd_password = None
    try:
        import keyring
        rd_password = keyring.get_password(KEYRING_SERVICE, device_id)
        if rd_password:
            print("  ✓ Retrieved permanent password from OS Credential Manager.")
    except Exception as e:
        print(f"  [Note] Could not read keyring: {e}")

    # Launch session
    launch_rustdesk_session(rd_id, rd_password, scale_adaptive=scale_adaptive)

def main():
    parser = argparse.ArgumentParser(description="Remote PC: One-Command Connect & Smart Wake")
    parser.add_argument("--device-id", default="default", help="Device ID (default: default)")
    parser.add_argument("--timeout", type=int, default=180, help="Boot wait timeout in seconds (default: 180)")
    parser.add_argument("--host", help="Broker host IP or domain")
    parser.add_argument("--port", type=int, default=None, help="Broker port (default: 8883)")
    parser.add_argument("--ca", help="Path to ca.crt")
    parser.add_argument("--creds", help="Path to credentials file")
    parser.add_argument("--no-wake", action="store_true", help="Do not send wake if PC is off")
    parser.add_argument("--no-scale-adaptive", action="store_true", help="Do not auto-apply scale adaptive view style")

    args = parser.parse_args()

    smart_connect(
        device_id=args.device_id,
        timeout=args.timeout,
        custom_host=args.host,
        custom_port=args.port,
        custom_ca=args.ca,
        custom_creds=args.creds,
        no_wake=args.no_wake,
        scale_adaptive=not args.no_scale_adaptive
    )

if __name__ == "__main__":
    main()
