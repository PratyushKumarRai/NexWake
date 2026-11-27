# Remote PC: Laptop Client Kit

> [!WARNING]
> **IMPORTANT SECURITY NOTICE**:
> This kit bundle contains unencrypted connection credentials (`laptop_credentials.json`).
> Once you have configured the dashboard or stored the credentials into your laptop's secure OS credential store (`keyring`), **immediately delete the ZIP file and the plain-text `laptop_credentials.json` file from your laptop's disk** to prevent unauthorized access.

This self-contained kit allows you to monitor your desktop PC status, wake it remotely, and connect via RustDesk with unattended access over secure MQTT TLS from your laptop anywhere in the world.

---

## Contents & Files in Kit
- `run_dashboard.bat` / `run_dashboard.sh`: **Full GUI Dashboard (PySide6)**: Visual telemetry cards, state pill, 3-step waking progress bar with countdown, and settings.
- `run_connect.bat` / `run_connect.sh`: **One-Command CLI Connect**: Wakes PC if off, monitors boot, and launches RustDesk session with automatic scale adaptive window fit.
- `run_save_password.bat` / `run_save_password.sh`: Stores your RustDesk permanent password securely into your laptop's OS Credential Manager (keyring) using a hidden prompt.
- `run_viewer.bat` / `run_viewer.sh`: Real-time status monitor (`[ ON ]`, `[ OFF ]`, `[ NOT RESPONDING ]`, CPU, RAM, uptime, RustDesk ID).
- `run_wake.bat` / `run_wake.sh`: Sends a wake signal to the ESP32 to cold-boot the PC.
- `laptop/`: PySide6 GUI application package and UI components.
- `remotepc/`: Shared core engine (MQTT client, state machine, wake controller, RustDesk verifier).
- `rustdesk.exe`: Official, verified portable RustDesk client.
- `laptop_credentials.json`: Isolated broker connection details using **ONLY** the `laptop` account.
- `ca.crt`: Root CA certificate for secure TLS v1.2 verification.

---

## First-Time Setup on Laptop

### Step 1: Install Python Dependencies
Ensure Python 3 is installed on your laptop ([python.org](https://www.python.org/downloads/)).
Open a terminal in this folder and install the required dependencies:
```bash
pip install -r requirements.txt
```
*Required packages:*
- `PySide6` (Graphical user interface)
- `paho-mqtt` (Secure TLS broker messaging)
- `keyring` (Encrypted OS credential storage)

### Step 2: Configure & Save Credentials
- **Option A (GUI Dashboard)**: Double-click **`run_dashboard.bat`**. On first launch, click *"Import RemotePC_LaptopKit Folder"* and select this folder. The dashboard will automatically move the broker password into your laptop's secure OS keyring and offer to delete the unencrypted `laptop_credentials.json`.
- **Option B (CLI)**: Double-click **`run_save_password.bat`** and enter the permanent password shown on your PC screen (keystrokes are hidden).

### Step 3: Secure Clean-up (Delete Plain-Text Credentials)
To ensure your secrets are safe:
1. Delete `laptop_credentials.json` from this folder.
2. Delete the downloaded `RemotePC_LaptopKit.zip` from your Downloads/Desktop.

---

## Daily Usage

### PySide6 GUI Dashboard
Double-click **`run_dashboard.bat`**.
- Real-time CPU, RAM, Uptime, and RustDesk ID cards.
- Live large status pill (`On`, `Off`, `Waking up`, `Not responding`, `Can't wake: ESP32 offline`).
- Single primary button: **"Connect"** when on, **"Wake and connect"** when off, **"Cancel"** with 3-step progress bar and countdown while waking.
- Remote screen automatically opens in **Scale Adaptive** mode to fit your laptop window without scrollbars.

### Command-Line Fast Connect
Double-click **`run_connect.bat`** (or run `python connect.py`).
- Automatic cold wake and connect without launching full dashboard.
