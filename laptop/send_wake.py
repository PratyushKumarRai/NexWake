#!/usr/bin/env python3
"""
Remote PC: Command-line Wake Sender (tools/send_wake.py)
Connects securely to the MQTT broker as 'laptop' and sends the wake command to the ESP32.
"""

import os
import sys
import json
import time
import argparse
import ssl
from pathlib import Path
import paho.mqtt.client as mqtt

LOCAL_DIR = Path(__file__).resolve().parent
DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
if not DEFAULT_SECRETS_DIR.exists():
    DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets"
REPO_SECRETS_DIR = Path(__file__).resolve().parent.parent / "secrets"

def find_credentials(custom_creds_path=None):
    """Locate and parse broker credentials."""
    if custom_creds_path is not None:
        target = Path(custom_creds_path)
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

def find_ca_cert(custom_ca_path=None, creds_data=None):
    """Locate ca.crt certificate."""
    if custom_ca_path and Path(custom_ca_path).exists():
        return str(Path(custom_ca_path).resolve())
    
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

def send_wake_command(host: str, port: int, ca_path: str, username: str, password: str,
                      device_id: str = "default", timeout: int = 15, wait_for_pc: bool = False):
    """
    Connect to MQTT broker over TLS, publish wake command, and wait for confirmation.
    """
    cmd_topic = f"nexwake/{device_id}/cmd"
    esp_status_topic = f"nexwake/{device_id}/esp/status"
    pc_status_topic = f"nexwake/{device_id}/pc/status"

    print(f"\n[Remote PC] Connecting to broker at {host}:{port} over TLS...")
    print(f"  User: {username} | Target Device: {device_id}")

    wake_confirmed = False
    pc_online = False
    esp_last_status = None

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            print("  ✓ Connected successfully to secure MQTT broker.")
            # Subscribe to status topics
            client.subscribe([(esp_status_topic, 1), (pc_status_topic, 1)])
        else:
            print(f"  ✗ Connection failed with return code {rc}")

    def on_message(client, userdata, msg):
        nonlocal wake_confirmed, pc_online, esp_last_status
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        
        if msg.topic == esp_status_topic:
            esp_last_status = payload
            if payload == "wake_sent":
                wake_confirmed = True
                print(f"  ✓ ESP32 confirmed: Wake-on-LAN magic packet broadcasted successfully!")
            elif payload == "online":
                print(f"  [Status] ESP32 is ONLINE and listening.")
            elif payload == "offline":
                print(f"  [Status] ESP32 is currently OFFLINE.")
        elif msg.topic == pc_status_topic:
            if payload == "online":
                pc_online = True
                print(f"  ✓ Target PC is now ONLINE and reporting to broker!")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"remotepc_sender_{int(time.time())}")
    client.on_connect = on_connect
    client.on_message = on_message

    if ca_path and Path(ca_path).exists():
        client.tls_set(ca_certs=ca_path)
    else:
        print("[Warning] No custom CA provided; attempting default TLS verification.")
        client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

    client.username_pw_set(username, password)

    try:
        client.connect(host, port, keepalive=30)
    except Exception as e:
        print(f"\n[Error] Unable to reach broker at {host}:{port}: {e}")
        return False

    client.loop_start()

    # Wait 2 seconds for initial connection and retained ESP status
    time.sleep(2)

    # Publish wake command
    print(f"\n[Action] Publishing 'wake' command to '{cmd_topic}' (QoS 1)...")
    res = client.publish(cmd_topic, "wake", qos=1)
    res.wait_for_publish(timeout=5)
    print("  ✓ Command sent to broker.")

    print(f"[Wait] Waiting up to {timeout} seconds for ESP32 acknowledgement...")
    start_time = time.time()
    while time.time() - start_time < timeout:
        if wake_confirmed:
            break
        time.sleep(0.5)

    if not wake_confirmed:
        if esp_last_status == "offline":
            print(f"\n[Warning] Wake command was queued on broker, but ESP32 is reported OFFLINE.")
            print("  Check that your ESP32 is plugged in and connected to 2.4 GHz Wi-Fi.")
        else:
            print(f"\n[Notice] No direct acknowledgement received from ESP32 within {timeout}s.")
            print("  The message was published to the broker with QoS 1.")

    if wait_for_pc:
        print("\n[Wait] Waiting for PC to boot and report 'online' (up to 60s)...")
        pc_start = time.time()
        while time.time() - pc_start < 60:
            if pc_online:
                break
            time.sleep(1)
        if not pc_online:
            print("  [Timeout] PC did not report online within 60 seconds.")

    client.loop_stop()
    client.disconnect()

    return wake_confirmed or res.is_published()

def main():
    parser = argparse.ArgumentParser(description="Remote PC: CLI Wake Sender (Laptop Tool)")
    parser.add_argument("--host", help="Broker host IP or domain")
    parser.add_argument("--port", type=int, default=None, help="Broker port (default: 8883)")
    parser.add_argument("--ca", help="Path to ca.crt certificate")
    parser.add_argument("--creds", help="Path to broker_credentials.json")
    parser.add_argument("--password", help="Laptop MQTT password (or reads from credentials file)")
    parser.add_argument("--device-id", default="default", help="Target device ID (default: 'default')")
    parser.add_argument("--timeout", type=int, default=15, help="Ack timeout in seconds (default: 15)")
    parser.add_argument("--wait-for-pc", action="store_true", help="Wait for PC to report online after waking")

    args = parser.parse_args()

    creds_data = find_credentials(args.creds)
    host = args.host or (creds_data.get("host") if creds_data else None)
    port = args.port or (creds_data.get("port", 8883) if creds_data else 8883)
    ca_path = find_ca_cert(args.ca, creds_data)

    username = creds_data.get("username", "laptop") if creds_data else "laptop"
    password = args.password or ""
    if not password and creds_data:
        password = creds_data.get("password") or creds_data.get("users", {}).get("laptop", {}).get("password", "")

    if not password:
        import getpass
        password = getpass.getpass("Enter 'laptop' MQTT password: ").strip()

    if not host or not password:
        print("[Error] Missing broker connection details.")
        print(f"Could not find credentials in {DEFAULT_SECRETS_DIR / 'broker_credentials.json'}.")
        print("Please provide --host, --port, and credentials file.")
        sys.exit(1)

    success = send_wake_command(
        host=host,
        port=port,
        ca_path=ca_path,
        username=username,
        password=password,
        device_id=args.device_id,
        timeout=args.timeout,
        wait_for_pc=args.wait_for_pc
    )

    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()
