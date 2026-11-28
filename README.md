<p align="center">
  <img src="docs/assets/nexwake_256.png" width="96" height="96" alt="NexWake logo">
</p>

# NexWake

> **Wake, connect, and control your PC from anywhere.**

NexWake is an open-source, end-to-end hardware-assisted remote desktop platform. It enables reliable remote power-on and unattended access for your desktop workstation from anywhere in the world, even behind carrier-grade NAT (CGNAT) or restrictive home firewalls.

- **Reliable Hardware Wake**: ESP32 microcontroller continuously listens via lightweight encrypted MQTT and injects Wake-on-LAN magic packets locally across your LAN broadcast subnet.
- **Zero Inbound Port Forwarding**: Desktop PC, ESP32, and Laptop all establish outbound TLS connections to a cloud MQTT broker (HiveMQ Cloud Free or self-hosted Mosquitto).
- **Hardened Cryptographic Security**: Passwords and 256-bit pairing keys are derived via RFC 5869 HKDF and stored in native OS Keyring / Credential Manager—never sent over the network in plain text.

## Screenshots

| NexWake Host (PC) | Laptop Dashboard |
|---|---|
| ![Host](docs/assets/screenshot-host.png) | ![Dashboard](docs/assets/screenshot-dashboard.png) |

![Demo](docs/assets/demo.gif)

---

## Architecture

```text
  +-------------------+
  |   Laptop Client   |
  |  (NexWake App)    |
  +---------+---------+
            |
            | 1. Publish "wake" command (MQTTS Port 8883)
            v
  +-----------------------------+
  |      Cloud MQTT Broker      |
  |  (HiveMQ Cloud or VPS TLS)  |
  +-------------+---------------+
                |
                | 2. Pushes "wake" to subscriber
                v
  +-------------+---------------+
  |   ESP32 Wake Hardware       |  <--- Always-on, 2.4 GHz Wi-Fi
  |  (Powered by USB charger)   |
  +-------------+---------------+
                |
                | 3. UDP Broadcast WoL Magic Packet (255.255.255.255:9)
                v
  +-------------+---------------+
  |      Target Desktop PC      |  <--- Wired Ethernet (Cat5e/Cat6)
  |   (Boots into Windows)      |
  +-------------+---------------+
            |          ^
 4. Publishes          | 5. Unattended Remote Desktop Session
    online status      |    (RustDesk Direct/Relay)
            v          |
     [Cloud Broker]    +---------------- Laptop Client
```

---

## What You Need

### Hardware Checklist
1. **Target Desktop PC**:
   - Motherboard with Wake-on-LAN support enabled in BIOS/UEFI.
   - Wired Ethernet connection to your home router (WoL is not supported over Wi-Fi sleep states).
   - Windows 10/11.
2. **ESP32 Microcontroller Board**:
   - Any standard ESP32 development board (e.g., ESP32-WROOM-32, NodeMCU ESP32).
   - Micro-USB or USB-C data cable for initial provisioning.
   - Dedicated 5V USB wall adapter (do NOT power from the target PC's USB ports, which power off in S5 shutdown).
3. **Client Laptop**:
   - Windows, macOS, or Linux laptop with network access.

### Accounts / Services
- **Option A (Recommended)**: Free account at [HiveMQ Cloud](https://www.hivemq.com/cloud/) (free tier includes 100 devices and 10 GB/month, no credit card required).
- **Option B (Self-Hosted)**: Any Linux VPS (Ubuntu/Debian on Hetzner, DigitalOcean, Linode, Oracle Cloud) with root SSH access.

---

## Quick Start — HiveMQ Cloud (Recommended, 15 Minutes)

### Step 1: Create Free Broker on HiveMQ Cloud
1. Sign up for a free tier account at [hivemq.com/cloud](https://www.hivemq.com/cloud/).
2. Click **Create Cluster** (Serverless Free tier).
3. Under **Access Management** &rarr; **Users**, add a username and strong password (e.g. `nexwake_user`).
4. Copy your **Cluster URL** (e.g. `xxxxxxxxxxxxxx.s1.eu.hivemq.cloud`).

### Step 2: Set Up NexWake Host on Your Desktop PC
1. Download or clone this repository to your Desktop PC.
2. Double-click **NexWake_Host.exe** (or `launch_nexwake_host.bat`).
3. When the **NexWake Host** window opens:
   - Go to **Setup Wizard** &rarr; select **HiveMQ Cloud Free**.
   - Paste your **Cluster URL**, **Username**, and **Password**.
   - Click **Test Connection** &rarr; confirm the green success notice.
   - In Step 3 (**Hardware Readiness**), review the checklist. Click **Fix All Detected Issues** to ensure Wake-on-LAN and Fast Startup are properly configured.
   - In Step 4 (**Pair Laptop**), click **Export Pairing File (.remotepc) to Desktop** and note the 8-character pairing code.

---

## Self-Hosted Setup — VPS (For Advanced Users)

If you prefer self-hosting Mosquitto on your own Linux VPS:

### 1-Click Automated Setup via NexWake Host
1. Open **NexWake Host** &rarr; go to **Server Connection** &rarr; choose **Self-Hosted VPS**.
2. Click **1-Click Auto-Setup VPS (SSH)...**.
3. Enter your VPS IP, SSH Port (22), Username (`root`), and SSH password.
4. Click **Start Auto-Setup**. NexWake will automatically:
   - Upload and execute `server/setup_mosquitto.sh`.
   - Configure a 1 GB swapfile and systemd service.
   - Generate secure random credentials for `pcagent`, `laptop`, and `esp32`.
   - Download the generated `ca.crt` root certificate via SFTP.
   - Populate and save your connection settings.

### Manual Setup Fallback
On your remote Ubuntu/Debian VPS, run:
```bash
wget https://raw.githubusercontent.com/your-repo/nexwake/main/server/setup_mosquitto.sh
chmod +x setup_mosquitto.sh
sudo ./setup_mosquitto.sh your-vps-ip
```

---

## ESP32 Setup

You do **not** need the Arduino IDE installed. The NexWake Host application flashes prebuilt firmware directly over USB.

### 1. Flash & Provision from PC App
1. Connect your ESP32 board to your Desktop PC using a USB data cable.
2. Open **NexWake Host** &rarr; navigate to **ESP32 Provisioning**.
3. Select your ESP32 COM port from the dropdown.
4. Click **Upload Prebuilt Firmware** (hold the `BOOT` button on the board if required during connecting).
5. Enter your home **2.4 GHz Wi-Fi SSID** and **Password** (ESP32 does not support 5 GHz Wi-Fi).
6. Verify the detected desktop MAC address, then click **Provision ESP32 over Serial**.
7. Once verified, disconnect the ESP32 from your PC and plug it into a standalone 5V USB wall adapter near your router.

### ESP32 Wiring Diagram
```text
  +-------------------------------------------------------------+
  |                     ESP32 Development Board                 |
  |                                                             |
  |  [USB 5V In] <==== Micro-USB Cable <==== 5V 1A Wall Charger |
  |                                                             |
  |  Antenna (2.4 GHz Wi-Fi) ~ ~ ~ > Home Wireless Router       |
  +-------------------------------------------------------------+
```
*(No external breadboard components or jumper wires needed for standard WoL; magic packets are transmitted over the local subnet broadcast).*

---

## Laptop Setup

1. Copy `NexWake_LaptopKit.zip` (exported from `tools/export_laptop_kit.py`) and your `.remotepc` pairing file to your laptop.
2. Extract the ZIP file and double-click **NexWake.exe** (or `launch_nexwake.bat`).
3. Click **Get Started**.
4. Select or drop your `.remotepc` pairing profile.
5. Enter the 8-character pairing code displayed by the host PC.
6. Click **Pair & Connect**. NexWake imports credentials into your laptop's OS Keyring, securely wipes the plain-text pairing file, and opens the live dashboard.

---

## First Wake

1. Shut down your Desktop PC (**Start &rarr; Shut Down**).
2. On your Laptop, open **NexWake**. Notice the PC status card updates to **Offline**.
3. Click the blue **Wake PC** button.
4. **What happens under the hood**:
   - Laptop publishes a signed wake command to `nexwake/<device_id>/cmd`.
   - ESP32 receives the command over TLS and transmits three UDP magic packets to `255.255.255.255:9`.
   - Motherboard network card detects magic packet and triggers ATX power-on.
   - Windows boots; `NexWake_Agent` background service launches automatically.
   - The agent publishes the live heartbeat to MQTT; dashboard changes to **Online**.
   - NexWake prompts to launch the remote desktop session via RustDesk.

---

## Top 10 Common Issues & Fixes

1. **PC does not turn on when Wake is clicked**:
   - Check motherboard BIOS/UEFI: ensure **Wake on LAN**, **Resume by PCIe Device**, or **Power On by PCI-E/PCI** is set to **Enabled**.
   - Ensure the Ethernet cable is plugged into a wall outlet / router port that stays powered (LED on RJ45 port should be lit when PC is powered off).
2. **ESP32 card shows "Offline" on Dashboard**:
   - Ensure ESP32 is powered from an independent 5V wall charger, not a PC USB port that powers down.
   - Ensure your home Wi-Fi SSID is 2.4 GHz (ESP32 cannot connect to 5 GHz-only bands).
3. **"Readiness Checklist shows Fast Startup enabled"**:
   - In NexWake Host, click **Fix All Detected Issues** (requires Administrator elevation). Fast Startup prevents pure S5 ACPI cold-wake on many Realtek/Intel NICs.
4. **RustDesk asks for a password on connection**:
   - NexWake automatically synchronizes HKDF-derived passwords. Click **Rotate Password** in Host settings or re-pair to synchronize the credentials into your OS Keyring.
5. **Connection Test fails with "SSLError: certificate verify failed"**:
   - For HiveMQ Cloud, ensure TLS mode is set to `system` (no CA certificate needed).
   - For self-hosted Mosquitto, ensure `ca.crt` is downloaded into `%ProgramData%\NexWake\secrets\ca.crt`.
6. **Port 8883 unreachable on Self-Hosted VPS**:
   - Check your VPS cloud provider's firewall / security group (e.g. Hetzner Cloud Console, AWS Security Groups) and allow inbound TCP port `8883`.
7. **ESP32 serial flashing fails with "Failed to connect"**:
   - Hold down the physical `BOOT` (or `IO0`) button on the ESP32 board while esptool is connecting, then release once flashing begins.
8. **Laptop app cannot find `.remotepc` file**:
   - Place the `.remotepc` file on your Desktop or Downloads folder; NexWake will auto-detect it on launch.
9. **Display resolution looks distorted or tiny on laptop**:
   - NexWake features Screen Adaptation. On the laptop dashboard, select **Screen Adaptation &rarr; Match Laptop** to synchronize your desktop resolution to your laptop display.
10. **Background agent not reporting vitals after reboot**:
    - Open Windows Services (`services.msc`) or Task Scheduler and confirm `NexWake_Agent` is present and set to run as `NT AUTHORITY\SYSTEM`.

---

## Privacy & Security Guarantees

- **Zero Plain-Text Credentials**: Connection tokens and pairing keys are never saved in plain text files. They are encrypted and stored in the native OS Credential Manager (Windows Credential Manager via `keyring`).
- **No Passwords over MQTT**: RustDesk remote access passwords never cross the broker. Both devices use **RFC 5869 HKDF-SHA256** with uniform rejection sampling to deterministically derive identical 16-character passwords from a shared master pairing secret.
- **Strict Topic ACLs**: Broker configurations isolate client permissions so laptop and ESP32 roles cannot read or tamper with unrelated topics.

---

## License

NexWake is licensed under the [MIT License](LICENSE). Copyright (c) 2026 NexWake Contributors.
