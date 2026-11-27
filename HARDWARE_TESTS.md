# Hardware & Physical Verification Checklist

This document tracks physical tests that require real hardware actions (power buttons, cable connections, router interactions) and cannot be simulated in automated software tests.

---

## Verified Hardware Baseline (Treat as True)
- **PC Platform**: Mercury H81 motherboard, Realtek PCIe FE onboard wired Ethernet, Windows 10 Pro.
- **Wake-on-LAN from Full Shutdown**: Verified functional on the local network using desktop WoL tools.
- **Router & Network**: Home router on 2.4 GHz Wi-Fi + wired Ethernet, behind ISP CGNAT (no inbound ports).

---

## HW-M2-01: ESP32 Automated Serial Provisioning & Flashing
- **Objective**: Verify that `tools/setup_esp32.py` detects the connected ESP32, flashes `firmware/bin/firmware.bin` via `esptool`, and provisions Wi-Fi credentials over serial.
- **Hardware Used**: ESP32-D0WD-V3 (rev 3.0, MAC `e0:5a:1b:6c:ff:30`), FTDI FT232R USB bridge.
- **Outcome**:
  - Firmware flashed to flash memory (4,194,304 bytes verified).
  - Wi-Fi provisioned to `Home-WiFi` on 2.4 GHz.
  - Assigned IP: `192.168.0.7`, Subnet: `255.255.255.0` (matching target PC network `192.168.0.4/24`).
  - Connected securely to VPS broker (`broker.example.com:8883`) via TLS using IP-based private CA cert.
  - Reported `online` to `remotepc/default/esp/status`.
- **Status**: [x] Verified on real physical hardware.

---

## HW-M2-02: End-to-End Wake from Full Shutdown via MQTT
- **Objective**: Validate that running `tools/send_wake.py` from an external network (e.g., laptop on phone hotspot) sends a `wake` command that powers on the fully shut-down PC.
- **Physical Test Executed by Product Owner**:
  - Target desktop PC was completely powered off (`shutdown /s /t 0`).
  - ESP32 remained powered and connected to Wi-Fi (`Home-WiFi`).
  - `send_wake.py` was executed from an external network/laptop.
  - WoL magic packet was received by the onboard Realtek NIC, and the PC cold-booted from S5 to Windows desktop.
- **Status**: [x] Verified on real physical hardware (Owner-reported).
- **Direct Agent Observations**:
  - `tools/send_wake.py` connected over TLS port 8883 as `laptop` and published `wake` with QoS 1 to `remotepc/default/cmd`.
  - ESP32 acknowledged receiving the command and broadcasted 3 bursts of 102-byte WoL magic packets on ports 9 & 7 to `192.168.0.255`, publishing `wake_sent` to `remotepc/default/esp/status`.
  - ESP32 remained connected and reporting `online`.
- **Items Not Directly Observable by Agent (Physical)**:
  - Physical spin-up of ATX power supply and motherboard fans during shutdown state.
  - Motherboard standby LED state while PC was shut down.
  - Cold power-state transition (ACPI S5 to S0).
  - External phone hotspot routing path to the cloud broker.

---

## HW-M4-01: PC Status Reporting & LWT Offline Detection
- **Objective**: Validate PC status reporting under clean shutdown, cold boot without login, and sudden power loss.
- **Physical Tests Executed by Product Owner**:
  1. Clean Shutdown: Running `shutdown /s /t 0` causes the laptop viewer to transition to `[ OFF ]` within seconds.
  2. Boot Without Login: PC powered on with no user logged in; background agent starts at boot and viewer transitions to `[ ON ]`.
  3. Power Cut / Unclean Disconnect: Sudden power loss causes status to transition to `[ NOT RESPONDING ]` and then `[ OFF ]` via broker LWT.
- **Status**: [x] Verified on real physical hardware (Owner-reported).
- **Direct Agent Observations**:
  - Background task `RemotePC_Agent` configured under `NT AUTHORITY\SYSTEM` with `/SC ONSTART`.
  - Executable, runtime, and secrets isolated in protected `C:\ProgramData\RemotePC` with locked-down ACLs.
  - Verified live JSON heartbeat over TLS port 8883 from PC Agent to `remotepc/default/pc/status`.
- **Items Not Directly Observable by Agent (Physical)**:
  - Physical power cord removal and wall socket switch state.
  - Screen state of target PC monitor while at the Windows lock screen.

---

## HW-M5-01: Unattended Remote Session from Cold Wake-up over Phone Hotspot
- **Objective**: Validate that running `tools/connect.py` from an external laptop (connected to a cellular phone hotspot) wakes the shut-down PC, detects the boot, and launches a RustDesk session into the Windows sign-in screen.
- **Physical Tests Executed by Product Owner**:
  1. Cold Wake: PC was shut down, laptop connected to phone cellular hotspot.
  2. Single Command: `run_connect.bat` executed; wake sent via ESP32, boot detected.
  3. Pre-Login Access: RustDesk Windows system service connected to the Windows sign-in screen with no one signed in.
  4. Remote Control: Windows account password typed into session to unlock desktop.
- **Status**: [x] Verified on real physical hardware (Owner-reported).
- **Direct Agent Observations**:
  - RustDesk Windows service installed in `C:\Program Files\RustDesk` running as LocalSystem.
  - RustDesk ID `987654321` discovered and published in heartbeat.
  - TLS connection to Hetzner broker (port 8883) verified from both PC and external laptop kit.
- **Items Not Directly Observable by Agent (Physical)**:
  - Phone hotspot connection and carrier cellular data path.
  - Windows logon screen display on physical monitor.
  - Physical keyboard typing of Windows password inside remote session.

---

## HW-M5-02: Automatic "Scale Adaptive" Remote Display Verification
- **Objective**: Verify that launching `run_connect.bat` automatically configures the session to fit a smaller laptop screen (e.g. 720p) from a 2K host desktop without manual toolbar interaction or remote resolution alteration.
- **Procedure**:
  1. Delete `%APPDATA%\RustDesk\config\peers\987654321.toml` on the laptop (or remove `view_style`).
  2. Run `run_connect.bat` on the laptop.
  3. Script executes `rustdesk_config.py`, sets `view_style = 'adaptive'`, and launches session.
  4. Confirm the remote 2K PC screen appears fully scaled inside the laptop window with no scrollbars.
- **Status**: [ ] Pending owner confirmation.

---

## HW-M6-02: Boot-Time SYSTEM Agent Unattended Reporting (Cold Wake, No Sign-In)
- **Objective**: Validate that the boot-time SYSTEM scheduled task starts and reports `ON` with live metrics before any user signs into Windows, and allows unattended remote session connection directly to the Windows sign-in screen over phone hotspot.
- **Physical Test Procedure (Owner Check)**:
  1. On the PC, shut down fully: `shutdown /s /t 0`.
  2. Disconnect laptop from home Wi-Fi and connect to mobile phone hotspot (external network).
  3. Launch `run_dashboard.bat` on the laptop.
  4. Confirm dashboard shows Desktop PC `[ Off ]` and ESP32 `Online`.
  5. Click `Wake and connect`.
  6. Observe progress: Step 1 (Sending wake) -> Step 2 (Waiting for PC).
  7. Do NOT touch or sign into the Desktop PC. Watch the PC physically power on and boot to the Windows lock / sign-in screen.
  8. Confirm laptop dashboard transitions to `[ On ]` with live CPU/RAM metrics *while the PC is still sitting at the lock screen without anyone logged in*.
  9. Confirm Step 3 launches RustDesk directly into the remote Windows sign-in screen, scaled adaptively to the laptop window.
- **Status**: [x] Verified on real physical hardware (Owner-accepted: cold wake from hotspot without sign-in working).

---

## HW-M7.6-01: Zero-Network RustDesk Password Auto-Sync & Rotation
- **Objective**: Validate deterministic RFC 5869 HKDF-SHA256 password derivation, password rotation in PC app, and seamless auto-synchronization to the laptop dashboard.
- **Physical Tests Executed by Product Owner**:
  1. Password sync works without typing passwords.
  2. Cold wake from mobile hotspot works with no sign-in.
  3. Password rotation works with laptop on and off.
- **Status**: [x] Verified on real physical hardware (Owner-accepted).

---

## HW-M8-05: Dynamic Screen Adaptation (1366x768) and 180 Hz Restore (2560x1440)
- **Objective**: Verify that connecting from a laptop dynamically changes the host PC screen to match the laptop (1366x768) during the session, and cleanly restores native 2560x1440 @ 180 Hz under all disconnect, crash, sleep, and reboot scenarios.
- **Physical Tests Executed and Confirmed by Product Owner**:
  1. **Normal Disconnect**: Connecting from laptop adapts PC screen to 1366x768; disconnecting from RustDesk restores PC to 2560x1440 @ 180 Hz.
  2. **Abrupt Process Termination (`taskkill`)**: Killing RustDesk on laptop causes the PC display helper to detect session drop and auto-restore 2560x1440 @ 180 Hz.
  3. **Network / Lid Drop**: Closing laptop lid or dropping network mid-session restores the PC to 2560x1440 @ 180 Hz.
  4. **Mid-Session Reboot Recovery**: Rebooting the PC while in matched 1366x768 mode boots cleanly into 2560x1440 @ 180 Hz via logon task self-healing without manual intervention.
  5. **Sign-In Screen Protection**: Connecting while PC is at Windows lock / sign-in screen safely falls back to Scale to fit with an informational banner, preventing display driver crashes.
  6. **Sleep Wakeup & Connect**: PC successfully awakens from sleep without bottleneck, establishes network route, and adapts resolution upon connection.
- **Status**: [x] Verified on real physical hardware (Owner-accepted).

---

## HW-M8-01: PC One-Click Installer & Fresh Deployment
- **Objective**: Verify that running `installer\Setup_NexWake.bat` on the PC installs the protected layout under `C:\ProgramData\NexWake`, applies locked ACLs, verifies RustDesk Authenticode signature, registers and starts `NexWake_Agent`, and verifies a live broker heartbeat before completion.
- **Procedure**:
  1. Right-click `installer\Setup_NexWake.bat` and click "Run as administrator" (or double-click to self-elevate).
  2. The installer runs:
     - Tests MQTT broker TLS connection.
     - Verifies `rustdesk.exe` SHA-256 and Authenticode signature (`Valid`).
     - Assembles standalone runtime and agent in `C:\ProgramData\RemotePC`.
     - Applies strict NTFS ACLs (Administrators & SYSTEM Full; Users Read-Only).
     - Registers and starts scheduled task `RemotePC_Agent`.
     - Subscribes to broker and verifies live heartbeat.
  3. Confirm installer prints `INSTALLATION SUCCESSFUL` with no reboot required.
- **Status**: [x] Verified on real physical hardware (Owner-accepted).

---

## HW-M8-02: Pairing a Second Laptop via .remotepc File & 8-Character Code
- **Objective**: Pair an additional client laptop without copying credentials folders or typing passwords.
- **Procedure**:
  1. In the PC app (`pc_app`), go to **Paired Laptops** -> click **+ Add a Laptop**.
  2. Type the laptop name (e.g. `Laptop 2`), choose destination (Desktop), and click **Create Pairing File...**.
  3. The PC app generates an encrypted `.remotepc` file and displays an 8-character code (e.g. `K7P9-M4X2`) with a live 10-minute countdown timer.
  4. Transfer the `.remotepc` file to the laptop (USB drive or local network).
  5. On the laptop, launch `run_dashboard.bat`, select **Import Pairing File (.remotepc)**, and choose the file.
  6. When prompted, type the 8-character code.
  7. Confirm dashboard reports `Pairing Complete!`, stores secrets in the OS keyring, and offers to delete the `.remotepc` file.
  8. Confirm laptop receives live status and can connect.
- **Status**: [x-] Partly tested on real physical hardware (Owner-accepted: unpair and re-pair of main laptop verified functional; second-device refusal untested due to single physical client).

---

## HW-M8-03: Removing a Laptop from PC App with Access Revocation
- **Objective**: Verify that removing a laptop in the PC app deletes its pairing key, revokes its broker login, and rotates the host password.
- **Procedure**:
  1. On the PC app, go to **Paired Laptops**.
  2. Locate the laptop to remove and click **Remove**.
  3. Confirm the removal prompt.
  4. Confirm that the laptop disappears from the roster, and the host password is automatically rotated to the next version.
  5. On the removed laptop, attempt to connect: confirm that access is rejected.
- **Status**: [x-] Partly tested on real physical hardware (Owner-accepted: unpair and re-pair of main laptop verified functional; second-device refusal untested due to single physical client).

---

## HW-M8-04: Watchdog Intent Respect (RustDesk Tray Stop vs Auto-Repair Notice)
- **Objective**: Verify that stopping RustDesk from the system tray pauses the watchdog, and abnormal exits trigger auto-repair with a visible notice in the PC app.
- **Procedure (Case 1: User Deliberately Stops Service in Tray)**:
  1. On the PC, open the system tray, right-click the RustDesk icon, and click "Stop service".
  2. Wait 45 seconds (longer than the 30-second heartbeat cycle).
  3. Run `sc.exe query RustDesk`: confirm service remains `STOPPED`.
  4. Open the PC app -> RustDesk Remote page: confirm setting `Keep remote access service running` is UNCHECKED with a note explaining the service was stopped from the tray.
  5. Re-check the box `Keep remote access service running`: confirm the service starts and the watchdog resumes.
- **Procedure (Case 2: Abnormal Crash / Cold Boot Repair)**:
  1. Forcefully kill the RustDesk process (`taskkill /F /IM rustdesk.exe`).
  2. Wait 30 seconds for the agent loop to run.
  3. Confirm the agent restarts the service.
  4. Open the PC app: confirm an amber notice banner appears: `Watchdog Notice: Restarted service - RustDesk remote access service was not running and has been automatically restarted.` with a Dismiss button.
- **Status**: [x] Verified on real physical hardware (Owner-accepted).


