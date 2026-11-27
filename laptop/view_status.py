#!/usr/bin/env python3
"""
Remote PC: Command-line Status Viewer (tools/view_status.py)
Monitors PC and ESP32 status from laptop over MQTT TLS.
Evaluates state (On, Off, Not responding) based on retained messages and heartbeat age.
"""

import os
import sys
import time
import json
import argparse
import ssl
from pathlib import Path
from typing import Optional, Dict

import paho.mqtt.client as mqtt

LOCAL_DIR = Path(__file__).resolve().parent
DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
if not DEFAULT_SECRETS_DIR.exists():
    DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets"
REPO_SECRETS_DIR = Path(__file__).resolve().parent.parent / "secrets"

HEARTBEAT_TIMEOUT = 25  # seconds before marked 'Not responding'

def find_credentials(custom_path: Optional[str] = None) -> Optional[Dict]:
    if custom_path is not None:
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

def format_uptime(seconds: int) -> str:
    """Format uptime in human readable format."""
    if seconds <= 0:
        return "0s"
    days = seconds // 86400
    hours = (seconds % 86400) // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)

def evaluate_pc_state(pc_data: Optional[Dict], now: float) -> tuple[str, str]:
    """
    Evaluate PC state (On, Off, Not responding) based on payload and heartbeat age.
    Returns: (display_state, description)
    """
    if not pc_data:
        return ("Unknown", "No status received from broker yet")

    state_raw = pc_data.get("state", "").lower()
    timestamp = pc_data.get("timestamp", 0)
    age = int(now - timestamp) if timestamp > 0 else 999999

    if state_raw == "offline":
        reason = pc_data.get("reason", "clean shutdown")
        return ("Off", f"System offline ({reason})")

    if state_raw == "online":
        if age <= HEARTBEAT_TIMEOUT:
            return ("On", f"Active (heartbeat {age}s ago)")
        else:
            return ("Not responding", f"Missed heartbeat! Last seen {age}s ago (threshold: {HEARTBEAT_TIMEOUT}s)")

    return ("Unknown", f"Unrecognized state: {state_raw}")

def render_display(device_id: str, host: str, port: int, pc_data: Optional[Dict],
                   esp_status: Optional[str], clear: bool = True):
    """Render terminal dashboard."""
    now = time.time()
    state, desc = evaluate_pc_state(pc_data, now)

    state_badge = {
        "On": "[  ON  ]",
        "Off": "[  OFF ]",
        "Not responding": "[ NOT RESPONDING ]",
        "Unknown": "[ UNKNOWN ]"
    }.get(state, f"[ {state.upper()} ]")

    esp_badge = {
        "online": "[ ONLINE ]",
        "offline": "[ OFFLINE ]",
        "wake_sent": "[ WAKE SENT ]"
    }.get((esp_status or "").lower(), "[ UNKNOWN ]")

    lines = [
        "=" * 64,
        f" Remote PC Status Monitor: '{device_id}' (Broker: {host}:{port})",
        "=" * 64,
        f" Desktop PC State   : {state_badge}  ({desc})"
    ]

    if pc_data and state in ("On", "Not responding"):
        cpu = pc_data.get("cpu_percent", "--")
        ram = pc_data.get("ram_percent", "--")
        uptime = format_uptime(pc_data.get("uptime_seconds", 0))
        rd_id = pc_data.get("rustdesk_id", "--")
        host_name = pc_data.get("hostname", "--")

        lines.extend([
            f"   Hostname         : {host_name}",
            f"   CPU Usage        : {cpu}%",
            f"   Memory (RAM)     : {ram}%",
            f"   System Uptime    : {uptime}",
            f"   RustDesk ID      : {rd_id}"
        ])

    lines.extend([
        "-" * 64,
        f" ESP32 WoL Receiver : {esp_badge}",
        "=" * 64,
        " (Press Ctrl+C to exit)"
    ])

    if clear and sys.stdout.isatty():
        os.system("cls" if sys.platform == "win32" else "clear")

    print("\n".join(lines))

def main():
    parser = argparse.ArgumentParser(description="Remote PC: CLI Status Viewer (Laptop Dashboard)")
    parser.add_argument("--host", help="Broker host IP or domain")
    parser.add_argument("--port", type=int, default=None, help="Broker port (default: 8883)")
    parser.add_argument("--ca", help="Path to ca.crt")
    parser.add_argument("--creds", help="Path to broker_credentials.json")
    parser.add_argument("--password", help="Laptop MQTT password")
    parser.add_argument("--device-id", default="default", help="Device ID (default: default)")
    parser.add_argument("--once", action="store_true", help="Print status once and exit")
    parser.add_argument("--timeout", type=int, default=4, help="Wait timeout for --once mode")

    args = parser.parse_args()

    creds_data = find_credentials(args.creds)
    host = args.host or (creds_data.get("host") if creds_data else None)
    port = args.port or (creds_data.get("port", 8883) if creds_data else 8883)
    ca_path = find_ca_cert(args.ca)

    username = creds_data.get("username", "laptop") if creds_data else "laptop"
    password = args.password or ""
    if not password and creds_data:
        password = creds_data.get("password") or creds_data.get("users", {}).get("laptop", {}).get("password", "")

    if not host:
        print("[Error] Missing broker host. Specify --host or ensure secrets exist.")
        sys.exit(1)

    if not password:
        import getpass
        password = getpass.getpass("Enter 'laptop' MQTT password: ").strip()

    pc_topic = f"nexwake/{args.device_id}/pc/status"
    esp_topic = f"nexwake/{args.device_id}/esp/status"

    pc_data: Optional[Dict] = None
    esp_status: Optional[str] = None
    connected = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal connected
        if rc == 0:
            connected = True
            client.subscribe([(pc_topic, 1), (esp_topic, 1)])
        else:
            print(f"[Error] Broker rejected connection (rc={rc})")

    def on_message(client, userdata, msg):
        nonlocal pc_data, esp_status
        payload_str = msg.payload.decode("utf-8", errors="replace").strip()
        if msg.topic == pc_topic:
            try:
                pc_data = json.loads(payload_str)
            except Exception:
                # Handle raw string status
                pc_data = {"state": payload_str, "timestamp": int(time.time())}
        elif msg.topic == esp_topic:
            esp_status = payload_str

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"remotepc_viewer_{int(time.time())}")
    client.on_connect = on_connect
    client.on_message = on_message

    if ca_path and Path(ca_path).exists():
        client.tls_set(ca_certs=ca_path)
    else:
        client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

    client.username_pw_set(username, password)

    try:
        client.connect(host, port, keepalive=30)
    except Exception as e:
        print(f"[Error] Failed to connect to {host}:{port}: {e}")
        sys.exit(1)

    client.loop_start()

    if args.once:
        time.sleep(args.timeout)
        client.loop_stop()
        client.disconnect()
        render_display(args.device_id, host, port, pc_data, esp_status, clear=False)
        sys.exit(0)

    try:
        while True:
            render_display(args.device_id, host, port, pc_data, esp_status, clear=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()
        print("\nViewer exited.")

if __name__ == "__main__":
    main()
