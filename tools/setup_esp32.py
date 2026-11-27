#!/usr/bin/env python3
"""
Remote PC: ESP32 Automated Setup & Provisioning Tool (tools/setup_esp32.py)
Automates board detection, driver checking, firmware flashing via esptool,
runtime serial provisioning, and cloud broker online status verification.
Wrapped by PC Agent Setup Wizard in Milestone M3.
"""

import os
import sys
import time
import json
import argparse
import subprocess
import ssl
import re
from pathlib import Path
from typing import Optional, List, Dict, Tuple, Callable

from remotepc.core.process_utils import run_silent

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    serial = None

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets"
if not DEFAULT_SECRETS_DIR.exists():
    DEFAULT_SECRETS_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets"
LOCAL_CONFIG_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake"
if not LOCAL_CONFIG_DIR.exists():
    LOCAL_CONFIG_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC"
LOCAL_CONFIG_PATH = LOCAL_CONFIG_DIR / "local_pc_config.json"

# Known USB-to-UART bridge Vendor/Product IDs
KNOWN_ESP32_CHIPS = [
    {"vid": 0x10C4, "pid": 0xEA60, "name": "Silicon Labs CP210x (CP2102/CP2104)"},
    {"vid": 0x1A86, "pid": 0x7523, "name": "WCH CH340 USB-Serial"},
    {"vid": 0x1A86, "pid": 0x5523, "name": "WCH CH341 USB-Serial"},
    {"vid": 0x0403, "pid": 0x6001, "name": "FTDI FT232R USB UART"},
    {"vid": 0x303A, "pid": 0x1001, "name": "Espressif USB-JTAG/Serial (ESP32-S3/C3)"},
]

DRIVER_INSTALL_LINKS = {
    "CH340": {
        "name": "WCH CH340/CH341 Driver",
        "url": "https://www.wch-ic.com/downloads/CH341SER_EXE.html"
    },
    "CP210x": {
        "name": "Silicon Labs CP210x VCP Driver",
        "url": "https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers"
    },
    "FTDI": {
        "name": "FTDI VCP Driver",
        "url": "https://ftdichip.com/drivers/vcp-drivers/"
    }
}

def detect_connected_boards() -> List[Dict]:
    """Detect connected ESP32 boards using serial port enumeration."""
    if serial is None:
        return []

    detected = []
    ports = serial.tools.list_ports.comports()
    for p in ports:
        board_match = None
        for chip in KNOWN_ESP32_CHIPS:
            if p.vid == chip["vid"] and p.pid == chip["pid"]:
                board_match = chip["name"]
                break
        
        # Also check description for generic matches
        desc_lower = (p.description or "").lower()
        if not board_match:
            if "cp210" in desc_lower:
                board_match = "Silicon Labs CP210x (detected by name)"
            elif "ch340" in desc_lower or "ch341" in desc_lower:
                board_match = "WCH CH340 (detected by name)"
            elif "ft232" in desc_lower or "ftdi" in desc_lower:
                board_match = "FTDI (detected by name)"
            elif "esp32" in desc_lower:
                board_match = "ESP32 USB Device"

        if board_match or "usb" in desc_lower or "serial" in desc_lower:
            detected.append({
                "port": p.device,
                "description": p.description,
                "vid": hex(p.vid) if p.vid else None,
                "pid": hex(p.pid) if p.pid else None,
                "chip_name": board_match or "Generic Serial/USB Port"
            })

    return detected

def check_missing_drivers() -> List[Dict]:
    """
    Check Windows Device Manager for uninstalled or erroring USB UART devices.
    Returns list of recommended drivers if devices are found missing drivers.
    """
    if sys.platform != "win32":
        return []

    ps_script = (
        "Get-PnpDevice -PresentOnly | "
        "Where-Object { $_.Status -ne 'OK' -or $_.Class -eq 'Ports' -or $_.Class -eq 'OtherDevices' } | "
        "Select-Object InstanceId, FriendlyName, Status, Problem"
    )
    try:
        res = run_silent(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=5
        )
        output = res.stdout.lower()
        recommendations = []
        if "1a86" in output or "ch340" in output:
            recommendations.append(DRIVER_INSTALL_LINKS["CH340"])
        if "10c4" in output or "cp210" in output:
            recommendations.append(DRIVER_INSTALL_LINKS["CP210x"])
        if "0403" in output or "ftdi" in output:
            recommendations.append(DRIVER_INSTALL_LINKS["FTDI"])
        return recommendations
    except Exception:
        return []

def get_local_pc_network_info() -> Dict:
    """
    Retrieve local PC Ethernet MAC address, IP address, and subnet.
    Saves to %LOCALAPPDATA%/RemotePC/local_pc_config.json (never committed to git).
    """
    info = {
        "mac": "",
        "ip": "",
        "subnet": "255.255.255.0",
        "network": "",
        "adapter_name": ""
    }

    if sys.platform == "win32":
        ps_cmd = (
            "$adapter = Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | Select-Object -First 1; "
            "if ($adapter) { "
            "  $ip = Get-NetIPAddress -InterfaceIndex $adapter.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -First 1; "
            "  [PSCustomObject]@{ "
            "    Name = $adapter.Name; "
            "    Mac = $adapter.MacAddress; "
            "    IP = if ($ip) { $ip.IPAddress } else { '' }; "
            "    Prefix = if ($ip) { $ip.PrefixLength } else { 24 } "
            "  } | ConvertTo-Json "
            "}"
        )
        try:
            res = run_silent(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout.strip())
                info["adapter_name"] = data.get("Name", "")
                info["mac"] = data.get("Mac", "").replace(":", "-").upper()
                info["ip"] = data.get("IP", "")
                prefix = data.get("Prefix", 24)
                if prefix == 24:
                    info["subnet"] = "255.255.255.0"
                if info["ip"]:
                    parts = info["ip"].split(".")
                    if len(parts) == 4:
                        info["network"] = f"{parts[0]}.{parts[1]}.{parts[2]}.0/{prefix}"
        except Exception as e:
            print(f"[Warning] Failed to query local network via PowerShell: {e}")

    # Fallback to saved local config if available
    if LOCAL_CONFIG_PATH.exists():
        try:
            with open(LOCAL_CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if not info["mac"] and "mac" in saved:
                    info["mac"] = saved["mac"]
                if not info["ip"] and "ip" in saved:
                    info["ip"] = saved["ip"]
        except Exception:
            pass

    # Persist detected info locally
    try:
        LOCAL_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOCAL_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=2)
    except Exception:
        pass

    return info

def normalize_provision_payload(payload: dict) -> dict:
    """
    Ensure the provisioning dictionary conforms to the flat JSON schema
    expected by firmware/esp32_firmware/esp32_firmware.ino:
      - cmd: "provision"
      - wifi_ssid: str
      - wifi_pass: str
      - broker_host: str
      - broker_port: int
      - username: str
      - password: str
      - pc_mac: str
      - device_id: str
      - ca_cert: str (optional)
    Accepts flat keys or nested dictionary formats seamlessly.
    """
    flat = {"cmd": "provision"}

    # Wi-Fi SSID
    if "wifi_ssid" in payload and payload["wifi_ssid"]:
        flat["wifi_ssid"] = str(payload["wifi_ssid"])
    elif "wifi" in payload and isinstance(payload["wifi"], dict) and "ssid" in payload["wifi"]:
        flat["wifi_ssid"] = str(payload["wifi"]["ssid"])
    else:
        flat["wifi_ssid"] = str(payload.get("ssid", ""))

    # Wi-Fi Password
    if "wifi_pass" in payload:
        flat["wifi_pass"] = str(payload["wifi_pass"])
    elif "wifi" in payload and isinstance(payload["wifi"], dict) and "password" in payload["wifi"]:
        flat["wifi_pass"] = str(payload["wifi"]["password"])
    else:
        flat["wifi_pass"] = str(payload.get("wpass", ""))

    # Broker Host
    if "broker_host" in payload and payload["broker_host"]:
        flat["broker_host"] = str(payload["broker_host"])
    elif "mqtt" in payload and isinstance(payload["mqtt"], dict) and "broker" in payload["mqtt"]:
        flat["broker_host"] = str(payload["mqtt"]["broker"])
    else:
        flat["broker_host"] = str(payload.get("host", ""))

    # Broker Port
    if "broker_port" in payload and payload["broker_port"]:
        flat["broker_port"] = int(payload["broker_port"])
    elif "mqtt" in payload and isinstance(payload["mqtt"], dict) and "port" in payload["mqtt"]:
        flat["broker_port"] = int(payload["mqtt"]["port"])
    else:
        flat["broker_port"] = 8883

    # Username
    if "username" in payload and payload["username"]:
        flat["username"] = str(payload["username"])
    elif "mqtt" in payload and isinstance(payload["mqtt"], dict) and "user" in payload["mqtt"]:
        flat["username"] = str(payload["mqtt"]["user"])
    else:
        flat["username"] = str(payload.get("broker_user", "esp32"))

    # Password
    if "password" in payload and payload["password"]:
        flat["password"] = str(payload["password"])
    elif "mqtt" in payload and isinstance(payload["mqtt"], dict) and "password" in payload["mqtt"]:
        flat["password"] = str(payload["mqtt"]["password"])
    else:
        flat["password"] = str(payload.get("broker_pass", ""))

    # Target PC MAC
    if "pc_mac" in payload and payload["pc_mac"]:
        flat["pc_mac"] = str(payload["pc_mac"])
    elif "target" in payload and isinstance(payload["target"], dict) and "mac" in payload["target"]:
        flat["pc_mac"] = str(payload["target"]["mac"])
    elif "target_mac" in payload and payload["target_mac"]:
        flat["pc_mac"] = str(payload["target_mac"])
    else:
        flat["pc_mac"] = ""

    # Device ID
    if "device_id" in payload and payload["device_id"]:
        flat["device_id"] = str(payload["device_id"])
    elif "mqtt" in payload and isinstance(payload["mqtt"], dict) and "device_id" in payload["mqtt"]:
        flat["device_id"] = str(payload["mqtt"]["device_id"])
    else:
        flat["device_id"] = "default"

    # CA Cert
    if "ca_cert" in payload and payload["ca_cert"]:
        flat["ca_cert"] = str(payload["ca_cert"])

    return flat

def probe_esp32_board(port: str, baud: int = 115200) -> dict:
    """
    Query ESP32 over serial to check if Remote PC firmware is installed and its current status.
    Returns:
        {
            "installed": bool,
            "status": "configured" | "unconfigured" | "unknown",
            "wifi_connected": bool,
            "local_ip": str,
            "mqtt_connected": bool,
            "raw": str
        }
    """
    res = {
        "installed": False,
        "status": "unknown",
        "wifi_connected": False,
        "local_ip": "",
        "mqtt_connected": False,
        "raw": ""
    }
    if serial is None:
        return res

    try:
        ser = serial.Serial(port, baud, timeout=1.5)
        time.sleep(0.15)
        ser.reset_input_buffer()
        ser.write(b'{"cmd":"status"}\n')
        ser.flush()
        start = time.time()
        while time.time() - start < 2.0:
            line = ser.readline().decode("utf-8", errors="replace").strip()
            if not line:
                continue
            res["raw"] = line
            if '"status"' in line:
                res["installed"] = True
                try:
                    data = json.loads(line)
                    res["status"] = data.get("status", "unknown")
                    res["wifi_connected"] = bool(data.get("wifi_connected", False))
                    res["local_ip"] = str(data.get("local_ip", ""))
                    res["mqtt_connected"] = bool(data.get("mqtt_connected", False))
                except Exception:
                    pass
                ser.close()
                return res
            elif '"pong"' in line or 'unconfigured' in line:
                res["installed"] = True
                res["status"] = "unconfigured"
                ser.close()
                return res
        ser.close()
    except Exception as e:
        res["raw"] = str(e)

    return res

def probe_firmware_installed(port: str, baud: int = 115200) -> bool:
    """Check if the Remote PC firmware is already running on the board."""
    info = probe_esp32_board(port, baud)
    return info["installed"]

def flash_firmware(
    port: str,
    bin_path: Optional[str] = None,
    offset: str = "0x0",
    baud: int = 115200,
    firmware_path: Optional[str] = None,
    interactive: Optional[bool] = None,
    log_callback: Optional[Callable[[str], None]] = None,
    progress_callback: Optional[Callable[[int, str], None]] = None
) -> bool:
    """
    Flash prebuilt firmware to ESP32 using esptool subprocess.
    Streams output in real-time if callbacks are provided.
    Includes fallback instructions for boards requiring manual BOOT button hold.
    Supports non-interactive mode for GUI calls.
    """
    target_path = bin_path or firmware_path
    if not target_path:
        cand = Path(__file__).resolve().parent.parent / "firmware" / "bin" / "firmware.bin"
        target_path = str(cand)

    msg_start = f"\n[Step 1/3] Flashing prebuilt firmware to ESP32 on {port} (baud: {baud})..."
    print(msg_start)
    if log_callback:
        log_callback(msg_start)

    bin_file = Path(target_path).resolve()
    if not bin_file.exists():
        err_msg = f"[Error] Firmware binary not found at: {bin_file}"
        print(err_msg)
        if log_callback:
            log_callback(err_msg)
        return False

    cmd = [
        sys.executable, "-m", "esptool",
        "--chip", "auto",
        "--port", port,
        "--baud", str(baud),
        "--before", "default-reset",
        "--after", "hard-reset",
        "write-flash", "-z",
        offset, str(bin_file)
    ]

    cmd_str = f"  Executing: {' '.join(cmd)}"
    print(cmd_str)
    if log_callback:
        log_callback(cmd_str)

    # Use streaming subprocess reading if callbacks are provided
    if log_callback or progress_callback:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        re_percent = re.compile(r'\((\d+)\s*%\)')
        buffer = []
        while True:
            char = proc.stdout.read(1)
            if not char and proc.poll() is not None:
                if buffer:
                    line = "".join(buffer).strip()
                    if line:
                        print(line)
                        if log_callback:
                            log_callback(line)
                break
            if char in ('\r', '\n'):
                line = "".join(buffer).strip()
                buffer.clear()
                if line:
                    print(line)
                    if log_callback:
                        log_callback(line)
                    if progress_callback:
                        m = re_percent.search(line)
                        if m:
                            try:
                                progress_callback(int(m.group(1)), line)
                            except Exception:
                                pass
            else:
                buffer.append(char)
        proc.wait()
        returncode = proc.returncode
    else:
        result = run_silent(cmd, capture_output=True, text=True)
        returncode = result.returncode
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)

    if returncode == 0:
        succ_msg = "  ✓ Firmware flashed successfully!"
        print(succ_msg)
        if log_callback:
            log_callback(succ_msg)
        if progress_callback:
            progress_callback(100, succ_msg)
        return True

    fail_msg = (
        "\n" + "=" * 65 + "\n"
        " ⚠️  ESP32 Flashing Failed to Sync\n"
        "=" * 65 + "\n"
        "How to put your ESP32 into Flash Mode:\n"
        "1. Press and HOLD the physical 'BOOT' (or 'IO0') button on the ESP32.\n"
        "2. While still holding 'BOOT', click (press & release) the 'EN' (or 'RST') button once.\n"
        "3. Release the 'BOOT' button.\n"
        "=" * 65
    )
    print(fail_msg)
    if log_callback:
        log_callback(fail_msg)

    if interactive is None:
        interactive = sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty()

    if interactive:
        try:
            retry = input("\nReady to retry? (Follow the 3 steps above first, then press Enter / Y) [Y/n]: ").strip().lower()
            if retry in ("", "y", "yes"):
                print("\nRetrying flash at 115200 baud...")
                retry_cmd = [
                    sys.executable, "-m", "esptool",
                    "--chip", "auto",
                    "--port", port,
                    "--baud", str(baud),
                    "--before", "no-reset",
                    "--after", "hard-reset",
                    "write-flash", "-z",
                    offset, str(bin_file)
                ]
                retry_res = run_silent(retry_cmd, capture_output=False)
                return retry_res.returncode == 0
        except (EOFError, OSError):
            pass

    return False

def provision_over_serial(
    port: str,
    config_payload: Optional[dict] = None,
    baud: int = 115200,
    timeout: int = 15,
    log_callback: Optional[Callable[[str], None]] = None,
    **kwargs
) -> bool:
    """
    Send JSON provisioning payload to ESP32 over serial (115200 baud).
    Uses a robust ping handshake to verify the firmware is listening.
    Accepts explicit config_payload dict or keyword arguments, normalized automatically.
    """
    raw_payload = config_payload if config_payload is not None else kwargs
    norm_payload = normalize_provision_payload(raw_payload)

    def emit_log(msg: str):
        print(msg)
        if log_callback:
            try:
                log_callback(msg)
            except Exception:
                pass

    emit_log(f"\n[Step 2/3] Provisioning ESP32 over serial on {port} (115200 baud)...")
    if serial is None:
        emit_log("[Error] pyserial is not installed.")
        return False

    try:
        ser = serial.Serial(port, baud, timeout=2)
        time.sleep(0.15)
        ser.reset_input_buffer()

        # Step A: Handshake - ping ESP32 until it responds
        emit_log("  Waiting for ESP32 firmware handshake...")
        handshake_ok = False
        for attempt in range(5):
            ser.write(b'{"cmd":"ping"}\n')
            ser.flush()
            time.sleep(0.3)
            line = ser.readline().decode("utf-8", errors="replace").strip()
            if line:
                emit_log(f"  [ESP32] {line}")
            if '"status":"pong"' in line or '"status": "pong"' in line or "Remote PC" in line or "unconfigured" in line:
                handshake_ok = True
                break

        if not handshake_ok:
            emit_log("  [Notice] Initial ping had no response; proceeding to send configuration...")

        # Step B: Send JSON configuration payload
        json_line = json.dumps(norm_payload) + "\n"
        emit_log(f"  Sending provisioning configuration ({len(json_line)} bytes)...")
        ser.write(json_line.encode("utf-8"))
        ser.flush()

        # Step C: Read response and startup log
        start = time.time()
        success = False
        while time.time() - start < timeout:
            line = ser.readline().decode("utf-8", errors="replace").strip()
            if line:
                emit_log(f"  [ESP32] {line}")
                if '"status":"ok"' in line or '"status": "ok"' in line:
                    success = True
                if "[Wi-Fi] Connected!" in line or "WL_CONNECTED" in line:
                    break

        ser.close()
        if success:
            emit_log("  ✓ Configuration saved to ESP32 NVS! Board is rebooting and connecting to Wi-Fi...")
            return True
        else:
            emit_log(f"  ✗ No acknowledgment received from ESP32 within {timeout}s.")
            return False

    except Exception as e:
        emit_log(f"[Error] Serial communication error on {port}: {e}")
        return False

def verify_esp32_online_mqtt(host: str, port: int, ca_path: str, username: str, password: str,
                             device_id: str = "default", timeout: int = 30) -> bool:
    """
    Listen on broker for ESP32 to publish 'online' status on remotepc/<device_id>/esp/status.
    """
    print(f"\n[Step 3/3] Monitoring cloud broker ({host}:{port}) for ESP32 online status...")
    if mqtt is None:
        print("[Warning] paho-mqtt not available; skipping online check.")
        return True

    status_topic = f"nexwake/{device_id}/esp/status"
    online_confirmed = False

    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            client.subscribe([(status_topic, 1), (f"remotepc/{device_id}/esp/status", 1)])

    def on_message(client, userdata, msg):
        nonlocal online_confirmed
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        print(f"  [MQTT Status] {msg.topic} -> {payload}")
        if payload == "online":
            online_confirmed = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"esp32_setup_checker_{int(time.time())}")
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
        print(f"  [Warning] Unable to connect setup checker to broker: {e}")
        return False

    client.loop_start()

    start = time.time()
    while time.time() - start < timeout:
        if online_confirmed:
            break
        time.sleep(0.5)

    client.loop_stop()
    client.disconnect()

    if online_confirmed:
        print("\n" + "=" * 65)
        print("  ✓ SUCCESS: ESP32 is ONLINE and ready to wake your PC!")
        print("=" * 65)
        return True
    else:
        print(f"\n  [Warning] ESP32 did not report 'online' within {timeout} seconds.")
        print("  Verify your 2.4 GHz Wi-Fi password and router connection.")
        return False

def main():
    parser = argparse.ArgumentParser(description="Remote PC: Automated ESP32 Setup & Provisioning")
    parser.add_argument("--port", help="Serial COM port for ESP32 (e.g. COM3)")
    parser.add_argument("--bin", help="Path to prebuilt firmware.bin (default: firmware/bin/firmware.bin)")
    parser.add_argument("--ssid", help="2.4 GHz Wi-Fi Network Name (SSID)")
    parser.add_argument("--wifi-pass", help="Wi-Fi Password")
    parser.add_argument("--host", help="Broker Host IP or domain")
    parser.add_argument("--broker-port", type=int, default=8883, help="Broker TLS Port (default: 8883)")
    parser.add_argument("--mac", help="Target PC Ethernet MAC address (e.g. 00:11:22:33:44:55)")
    parser.add_argument("--device-id", default="default", help="Device ID (default: default)")
    parser.add_argument("--skip-flash", action="store_true", help="Skip flashing, only provision over serial")
    parser.add_argument("--force-flash", action="store_true", help="Force re-flashing even if firmware is already installed")
    parser.add_argument("--skip-mqtt-check", action="store_true", help="Skip waiting for MQTT online confirmation")

    args = parser.parse_args()

    print("=" * 65)
    print(" Remote PC: ESP32 Automated Setup & Provisioning Wizard")
    print("=" * 65)

    # 1. Detect connected boards
    boards = detect_connected_boards()
    selected_port = args.port

    if not selected_port:
        if not boards:
            print("\n[!] No connected ESP32 boards detected on any COM port.")
            print("Checking Windows Device Manager for missing drivers...")
            missing = check_missing_drivers()
            if missing:
                print("\nMissing driver detected for connected hardware:")
                for d in missing:
                    print(f"  -> {d['name']}: {d['url']}")
                print("\nPlease download and install the official driver, then re-run setup.")
            else:
                print("Please plug your ESP32 board into a USB port using a data cable and re-run.")
            sys.exit(1)
        elif len(boards) == 1:
            selected_port = boards[0]["port"]
            print(f"\n✓ Detected ESP32 on {selected_port}: {boards[0]['chip_name']}")
        else:
            print(f"\nMultiple serial devices detected:")
            for idx, b in enumerate(boards):
                print(f"  [{idx+1}] {b['port']} - {b['chip_name']} ({b['description']})")
            choice = input(f"Select device (1-{len(boards)}) [1]: ").strip()
            idx = int(choice) - 1 if choice.isdigit() and 1 <= int(choice) <= len(boards) else 0
            selected_port = boards[idx]["port"]

    # 2. Local PC Network and MAC Address detection
    print("\nDetecting local PC network configuration...")
    net_info = get_local_pc_network_info()
    pc_mac = args.mac or net_info.get("mac")
    pc_ip = net_info.get("ip")
    pc_net = net_info.get("network")

    print(f"  PC Network Interface: {net_info.get('adapter_name') or 'Ethernet'}")
    print(f"  PC IP Address:        {pc_ip or 'Unknown'}")
    print(f"  PC Network Subnet:    {pc_net or 'Unknown'}")
    print(f"  Target PC MAC (WoL):  {pc_mac or 'Unknown'}")

    if not pc_mac:
        pc_mac = input("Enter target PC MAC address (e.g. 00:11:22:33:44:55): ").strip()

    # 3. Wi-Fi Credentials
    print("\n--- 2.4 GHz Wi-Fi Configuration ---")
    print("IMPORTANT: The ESP32 only connects to 2.4 GHz Wi-Fi networks.")
    print("It MUST be connected to the SAME router/local network as your PC's Ethernet.")
    if pc_net:
        print(f"(Expected local subnet: {pc_net})")

    wifi_ssid = args.ssid
    if not wifi_ssid:
        wifi_ssid = input("Enter your 2.4 GHz Wi-Fi Network Name (SSID): ").strip()

    wifi_pass = args.wifi_pass
    if wifi_pass is None:
        import getpass
        wifi_pass = getpass.getpass("Enter your Wi-Fi Password: ").strip()

    # 4. Load Broker Credentials & CA cert
    candidate_secrets = [
        DEFAULT_SECRETS_DIR / "broker_credentials.json",
        Path("C:/ProgramData/NexWake/secrets/broker_credentials.json"),
        Path("C:/ProgramData/RemotePC/secrets/broker_credentials.json")
    ]
    creds_file = next((f for f in candidate_secrets if f.exists()), candidate_secrets[0])

    candidate_cas = [
        DEFAULT_SECRETS_DIR / "ca.crt",
        Path("C:/ProgramData/NexWake/secrets/ca.crt"),
        Path("C:/ProgramData/RemotePC/secrets/ca.crt")
    ]
    ca_file = next((f for f in candidate_cas if f.exists()), candidate_cas[0])

    if not creds_file.exists():
        print(f"\n[Error] Broker credentials not found at {creds_file}.")
        print("Please ensure Milestone M1 broker setup has completed.")
        sys.exit(1)

    with open(creds_file, "r", encoding="utf-8") as f:
        creds_data = json.load(f)

    broker_host = args.host or creds_data.get("host")
    broker_port = args.broker_port or creds_data.get("port", 8883)
    esp32_user = "esp32"
    esp32_pass = creds_data.get("users", {}).get("esp32", {}).get("password", "")
    laptop_pass = creds_data.get("users", {}).get("laptop", {}).get("password", "")

    ca_content = ""
    if ca_file.exists():
        with open(ca_file, "r", encoding="utf-8") as f:
            ca_content = f.read().strip()

    # 5. Flash Firmware if not skipped or already installed
    bin_path = args.bin or str(Path(__file__).resolve().parent.parent / "firmware" / "bin" / "firmware.bin")
    should_flash = not args.skip_flash

    if should_flash and not getattr(args, "force_flash", False):
        if probe_firmware_installed(selected_port):
            print("\n✓ Remote PC firmware is already installed on ESP32! Skipping flash.")
            should_flash = False

    if should_flash:
        flash_success = flash_firmware(selected_port, bin_path)
        if not flash_success:
            print("\n[Error] Flashing failed. Setup aborted.")
            sys.exit(1)
    else:
        print("\n[Info] Proceeding directly to Wi-Fi provisioning.")

    # 6. Serial Provisioning
    prov_payload = {
        "cmd": "provision",
        "wifi_ssid": wifi_ssid,
        "wifi_pass": wifi_pass,
        "broker_host": broker_host,
        "broker_port": broker_port,
        "username": esp32_user,
        "password": esp32_pass,
        "pc_mac": pc_mac,
        "device_id": args.device_id,
        "ca_cert": ca_content
    }

    prov_ok = provision_over_serial(selected_port, prov_payload)
    if not prov_ok:
        print("\n[Error] Serial provisioning failed.")
        sys.exit(1)

    # 7. Online Verification
    if not args.skip_mqtt_check:
        online = verify_esp32_online_mqtt(
            host=broker_host,
            port=broker_port,
            ca_path=str(ca_file) if ca_file.exists() else None,
            username="laptop",
            password=laptop_pass,
            device_id=args.device_id,
            timeout=35
        )
        sys.exit(0 if online else 1)

    sys.exit(0)

if __name__ == "__main__":
    main()
