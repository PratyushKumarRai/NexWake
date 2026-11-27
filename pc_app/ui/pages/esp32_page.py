"""
Remote PC: ESP32 Setup & Provisioning Page (pc_app/ui/pages/esp32_page.py)
Wraps tools/setup_esp32.py with:
- Non-blocking QThread worker for flashing and provisioning (UI never freezes)
- Real-time percentage progress bar during esptool flashing
- Direct USB board hardware probe (shows whether Remote PC firmware is installed & Wi-Fi state)
- 1-Click Launch Terminal Wizard button for users who prefer the interactive terminal
- Robust error handling and physical BOOT button guidance
"""

import os
import sys
import json
import time
import subprocess
from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QComboBox, QLineEdit, QPlainTextEdit, QMessageBox,
    QProgressBar
)
from PySide6.QtCore import Qt, QThread, Signal

from tools.setup_esp32 import (
    detect_connected_boards,
    check_missing_drivers,
    flash_firmware,
    provision_over_serial,
    verify_esp32_online_mqtt,
    probe_esp32_board
)
from pc_app.platforms.base import WakeConfigurator
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap

WORKSPACE_DIR = Path(__file__).resolve().parent.parent.parent.parent


class ESP32Worker(QThread):
    log_line = Signal(str)
    progress = Signal(int)
    finished_signal = Signal(bool, str)

    def __init__(self, mode: str, port: str, **kwargs):
        super().__init__()
        self.mode = mode
        self.port = port
        self.kwargs = kwargs

    def run(self):
        if self.mode == "flash":
            firmware_bin = self.kwargs.get("firmware_bin")
            try:
                ok = flash_firmware(
                    port=self.port,
                    bin_path=str(firmware_bin),
                    interactive=False,
                    log_callback=lambda line: self.log_line.emit(line),
                    progress_callback=lambda pct, line: self.progress.emit(pct)
                )
                msg = "Firmware flashed successfully!" if ok else "Flashing failed."
                self.finished_signal.emit(ok, msg)
            except Exception as e:
                self.log_line.emit(f"[Flasher Error] {e}")
                self.finished_signal.emit(False, str(e))

        elif self.mode == "provision":
            payload = self.kwargs.get("payload", {})
            try:
                ok = provision_over_serial(
                    port=self.port,
                    config_payload=payload,
                    timeout=20,
                    log_callback=lambda line: self.log_line.emit(line)
                )
                msg = "ESP32 provisioned successfully!" if ok else "Serial provisioning failed."
                self.finished_signal.emit(ok, msg)
            except Exception as e:
                self.log_line.emit(f"[Provisioning Error] {e}")
                self.finished_signal.emit(False, str(e))


class ESP32SetupPage(QWidget):
    def __init__(self, configurator: WakeConfigurator, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.configurator = configurator
        self.theme = theme
        self._worker = None

        user_secrets = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "broker_credentials.json"
        candidate_secrets = [
            user_secrets,
            Path("C:/ProgramData/NexWake/secrets/broker_credentials.json"),
            WORKSPACE_DIR / "secrets" / "broker_credentials.json",
            Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets" / "broker_credentials.json",
            Path("C:/ProgramData/RemotePC/secrets/broker_credentials.json")
        ]
        self.secrets_file = next((s for s in candidate_secrets if s.exists()), user_secrets)

        user_ca = Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "ca.crt"
        candidate_cas = [
            user_ca,
            Path("C:/ProgramData/NexWake/secrets/ca.crt"),
            WORKSPACE_DIR / "secrets" / "ca.crt",
            Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets" / "ca.crt",
            Path("C:/ProgramData/RemotePC/secrets/ca.crt")
        ]
        self.ca_file = next((c for c in candidate_cas if c.exists()), user_ca)

        candidate_bins = [
            WORKSPACE_DIR / "firmware" / "bin" / "firmware.bin",
            WORKSPACE_DIR / "firmware" / "bin" / "esp32_firmware.ino.merged.bin",
            WORKSPACE_DIR / "pc_app" / "firmware" / "bin" / "firmware.bin",
            WORKSPACE_DIR / "firmware" / ".pio" / "build" / "esp32dev" / "firmware.bin",
            Path.cwd() / "firmware" / "bin" / "firmware.bin"
        ]
        self.firmware_bin = next((b for b in candidate_bins if b.exists()), candidate_bins[0])

        self._init_ui()
        self.refresh_ports()
        self.check_online_status()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title Row with Terminal Wizard Button
        header_row = QHBoxLayout()
        header_title = QLabel("ESP32 Wake Hardware Provisioning", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        header_row.addWidget(header_title)
        header_row.addStretch()

        self.btn_terminal = QPushButton(">_ Launch Terminal Setup Wizard", self)
        self.btn_terminal.setToolTip("Open the interactive setup wizard in a Windows Command Prompt")
        self.btn_terminal.setStyleSheet(
            "QPushButton { background-color: #0F172A; color: #38BDF8; font-weight: 600; "
            "border: 1px solid #334155; border-radius: 6px; padding: 6px 14px; font-family: Consolas, monospace; }"
            "QPushButton:hover { background-color: #1E293B; border-color: #38BDF8; }"
        )
        self.btn_terminal.clicked.connect(self._launch_terminal_wizard)
        header_row.addWidget(self.btn_terminal)
        main_layout.addLayout(header_row)

        # Hardware Guidance Banner Card
        banner_card = QFrame(self)
        banner_card.setObjectName("HardwareBanner")
        b_layout = QVBoxLayout(banner_card)
        b_layout.setContentsMargins(14, 14, 14, 14)
        b_layout.setSpacing(4)
        lbl_b_title = QLabel("⚠️ Hardware Requirements Reminder", banner_card)
        lbl_b_title.setStyleSheet(f"font-weight: 700; color: {self.theme.banner_fg}; font-size: 13px;")
        lbl_b_text = QLabel(
            "• Wi-Fi Frequency: Must connect to a 2.4 GHz Wi-Fi network (ESP32 does not support 5 GHz).\n"
            "• Local Subnet: Must be on the SAME home router / broadcast domain as this Desktop PC.\n"
            "• Deployment Power: Power the ESP32 using an independent USB 5V wall charger (not PC USB port).",
            banner_card
        )
        lbl_b_text.setStyleSheet(f"color: {self.theme.banner_fg}; font-size: 12px;")
        b_layout.addWidget(lbl_b_title)
        b_layout.addWidget(lbl_b_text)
        main_layout.addWidget(banner_card)

        # Step 1: Hardware Status & Port Card
        step1_card = QFrame(self)
        step1_card.setObjectName("ESP32PortCard")
        step1_layout = QVBoxLayout(step1_card)
        step1_layout.setContentsMargins(16, 16, 16, 16)
        step1_layout.setSpacing(12)

        lbl_s1_title = QLabel("Step 1: Board Detection & Firmware Status", step1_card)
        lbl_s1_title.setStyleSheet("font-weight: 700; font-size: 14px;")
        step1_layout.addWidget(lbl_s1_title)

        # Port Detection Row
        p_row = QHBoxLayout()
        lbl_port = QLabel("Connected Port:", step1_card)
        lbl_port.setStyleSheet("font-weight: 600; min-width: 110px;")
        self.combo_ports = QComboBox(step1_card)
        self.combo_ports.currentIndexChanged.connect(self._on_port_changed)

        self.btn_refresh_ports = QPushButton("Refresh Ports", step1_card)
        self.btn_refresh_ports.clicked.connect(self.refresh_ports)

        self.btn_probe_board = QPushButton("Probe Board (USB)", step1_card)
        self.btn_probe_board.setToolTip("Test serial handshake and verify if Remote PC firmware is installed")
        self.btn_probe_board.clicked.connect(self.probe_board_hardware)

        p_row.addWidget(lbl_port)
        p_row.addWidget(self.combo_ports, stretch=1)
        p_row.addWidget(self.btn_refresh_ports)
        p_row.addWidget(self.btn_probe_board)
        step1_layout.addLayout(p_row)

        # Status Badges Box
        self.badges_frame = QFrame(step1_card)
        self.badges_frame.setObjectName("StatusBadgesFrame")
        self.badges_frame.setStyleSheet(
            f"#StatusBadgesFrame {{ background-color: {self.theme.bg_sidebar}; border: 1px solid {self.theme.border}; border-radius: 8px; }}"
        )
        badges_layout = QVBoxLayout(self.badges_frame)
        badges_layout.setContentsMargins(14, 12, 14, 12)
        badges_layout.setSpacing(8)

        # Firmware Installed Badge Row
        fw_row = QHBoxLayout()
        self.lbl_fw_hdr = QLabel("Firmware Status:", self.badges_frame)
        self.lbl_fw_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {self.theme.text_primary};")
        self.lbl_fw_status = QLabel("Checking...", self.badges_frame)
        self.lbl_fw_status.setStyleSheet("font-size: 12px; font-weight: 600;")
        fw_row.addWidget(self.lbl_fw_hdr)
        fw_row.addWidget(self.lbl_fw_status, stretch=1)
        badges_layout.addLayout(fw_row)

        # Wi-Fi State Badge Row
        wifi_stat_row = QHBoxLayout()
        self.lbl_wifi_hdr = QLabel("ESP32 Wi-Fi:", self.badges_frame)
        self.lbl_wifi_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {self.theme.text_primary};")
        self.lbl_wifi_status = QLabel("Unconfigured", self.badges_frame)
        self.lbl_wifi_status.setStyleSheet(f"font-size: 12px; color: {self.theme.text_secondary};")
        wifi_stat_row.addWidget(self.lbl_wifi_hdr)
        wifi_stat_row.addWidget(self.lbl_wifi_status, stretch=1)
        badges_layout.addLayout(wifi_stat_row)

        # MQTT Cloud Broker Badge Row
        mqtt_row = QHBoxLayout()
        self.lbl_mqtt_hdr = QLabel("Cloud Broker (TLS):", self.badges_frame)
        self.lbl_mqtt_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {self.theme.text_primary};")
        self.lbl_esp_status_text = QLabel("Checking live broker status...", self.badges_frame)
        self.lbl_esp_status_text.setStyleSheet(f"font-size: 12px; color: {self.theme.text_secondary};")
        mqtt_row.addWidget(self.lbl_mqtt_hdr)
        mqtt_row.addWidget(self.lbl_esp_status_text, stretch=1)

        self.btn_check_online = QPushButton("Verify Cloud", self.badges_frame)
        self.btn_check_online.setProperty("class", "btn-small")
        self.btn_check_online.setIcon(get_svg_icon("refresh", color=self.theme.text_primary, size=13))
        self.btn_check_online.clicked.connect(self.check_online_status)
        mqtt_row.addWidget(self.btn_check_online)

        badges_layout.addLayout(mqtt_row)
        step1_layout.addWidget(self.badges_frame)

        # Flashing Action & Real-time Progress Bar
        flash_act_layout = QVBoxLayout()
        flash_btn_row = QHBoxLayout()
        self.btn_flash = QPushButton("Flash Firmware to ESP32", step1_card)
        self.btn_flash.setProperty("class", "btn-primary")
        self.btn_flash.setIcon(get_svg_icon("zap", color=self.theme.accent_text, size=16))
        self.btn_flash.clicked.connect(self._flash_firmware)
        flash_btn_row.addWidget(self.btn_flash)
        flash_btn_row.addStretch()
        flash_act_layout.addLayout(flash_btn_row)

        self.progress_bar = QProgressBar(step1_card)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        self.progress_bar.setStyleSheet(
            "QProgressBar { border: 1px solid #CBD5E1; border-radius: 6px; text-align: center; font-size: 10px; }"
            "QProgressBar::chunk { background-color: #2563EB; border-radius: 5px; }"
        )
        flash_act_layout.addWidget(self.progress_bar)

        lbl_boot_note = QLabel(
            "💡 Boot Button Tip: If flashing stalls at 'Connecting....._____.....', press and hold the physical "
            "'BOOT' button on the ESP32 board until the progress percentage begins, then release it.",
            step1_card
        )
        lbl_boot_note.setStyleSheet(f"color: {self.theme.text_muted}; font-size: 11px;")
        lbl_boot_note.setWordWrap(True)
        flash_act_layout.addWidget(lbl_boot_note)
        step1_layout.addLayout(flash_act_layout)

        main_layout.addWidget(step1_card)

        # Step 2: Wi-Fi Provisioning Card
        prov_card = QFrame(self)
        prov_card.setObjectName("ESP32ProvCard")
        prov_layout = QVBoxLayout(prov_card)
        prov_layout.setContentsMargins(16, 16, 16, 16)
        prov_layout.setSpacing(10)

        lbl_prov_title = QLabel("Step 2: Wi-Fi & PC Pairing Configuration", prov_card)
        lbl_prov_title.setStyleSheet("font-weight: 700; font-size: 14px;")
        prov_layout.addWidget(lbl_prov_title)

        wifi_row = QHBoxLayout()
        wifi_box = QVBoxLayout()
        lbl_ssid = QLabel("2.4 GHz Wi-Fi SSID:", prov_card)
        self.txt_ssid = QLineEdit(prov_card)
        self.txt_ssid.setPlaceholderText("Home Wi-Fi Network Name")
        wifi_box.addWidget(lbl_ssid)
        wifi_box.addWidget(self.txt_ssid)

        pass_box = QVBoxLayout()
        lbl_wpass = QLabel("Wi-Fi Password (Hidden):", prov_card)
        self.txt_wpass = QLineEdit(prov_card)
        self.txt_wpass.setEchoMode(QLineEdit.Password)
        pass_box.addWidget(lbl_wpass)
        pass_box.addWidget(self.txt_wpass)

        wifi_row.addLayout(wifi_box, stretch=1)
        wifi_row.addLayout(pass_box, stretch=1)
        prov_layout.addLayout(wifi_row)

        # Target MAC
        mac_box = QVBoxLayout()
        lbl_mac = QLabel("Target Desktop MAC Address (WoL Target):", prov_card)
        self.txt_mac = QLineEdit(prov_card)
        primary_adapter = self.configurator.get_primary_wired_adapter()
        if primary_adapter:
            self.txt_mac.setText(primary_adapter.get("MacAddress", ""))
        mac_box.addWidget(lbl_mac)
        mac_box.addWidget(self.txt_mac)
        prov_layout.addLayout(mac_box)

        # Provision Button
        prov_btn_row = QHBoxLayout()
        self.btn_provision = QPushButton("Provision ESP32 over Serial", prov_card)
        self.btn_provision.setProperty("class", "btn-primary")
        self.btn_provision.setIcon(get_svg_icon("zap", color=self.theme.accent_text, size=16))
        self.btn_provision.clicked.connect(self._provision_board)
        prov_btn_row.addWidget(self.btn_provision)
        prov_btn_row.addStretch()
        prov_layout.addLayout(prov_btn_row)

        main_layout.addWidget(prov_card)

        # Flasher & Serial Output Log Box
        log_header_row = QHBoxLayout()
        lbl_out = QLabel("Live Flasher & Serial Activity Log:", self)
        lbl_out.setStyleSheet("font-weight: 600; font-size: 12px;")
        log_header_row.addWidget(lbl_out)
        log_header_row.addStretch()

        btn_clear_log = QPushButton("Clear Log", self)
        btn_clear_log.setProperty("class", "btn-small")
        btn_clear_log.clicked.connect(lambda: self.txt_log.clear())
        log_header_row.addWidget(btn_clear_log)
        main_layout.addLayout(log_header_row)

        self.txt_log = QPlainTextEdit(self)
        self.txt_log.setReadOnly(True)
        self.txt_log.setFixedHeight(130)
        self.txt_log.setStyleSheet("font-family: Consolas, 'Courier New', monospace; font-size: 11px;")
        main_layout.addWidget(self.txt_log)

        main_layout.addStretch()

    def _launch_terminal_wizard(self):
        """Open the interactive setup_esp32.py in an external Command Prompt window."""
        script_path = WORKSPACE_DIR / "tools" / "setup_esp32.py"
        venv_py = WORKSPACE_DIR / ".venv" / "Scripts" / "python.exe"
        py_exec = str(venv_py) if venv_py.exists() else sys.executable
        self.txt_log.appendPlainText(f"[Wizard] Launching interactive setup in terminal: {script_path.name}...")
        cmd = f'start cmd.exe /k "cd /d ""{WORKSPACE_DIR}"" && ""{py_exec}"" ""{script_path}"""'
        subprocess.Popen(cmd, shell=True)

    def refresh_ports(self):
        self.combo_ports.clear()
        boards = detect_connected_boards()
        if boards:
            for b in boards:
                self.combo_ports.addItem(f"{b['port']} - {b['chip_name']} ({b['description']})", b["port"])
            self.btn_flash.setEnabled(True)
            self.btn_provision.setEnabled(True)
            self.btn_probe_board.setEnabled(True)
            self.probe_board_hardware()
        else:
            self.combo_ports.addItem("No USB-to-UART / ESP32 device detected", None)
            self.btn_flash.setEnabled(False)
            self.btn_provision.setEnabled(False)
            self.btn_probe_board.setEnabled(False)
            self.lbl_fw_status.setText("No ESP32 connected via USB")
            self.lbl_fw_status.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")
            self.lbl_wifi_status.setText("Disconnected")
            self.lbl_wifi_status.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")

        missing = check_missing_drivers()
        if missing:
            names = ", ".join([d["name"] for d in missing])
            self.txt_log.appendPlainText(f"[!] Warning: Possible missing USB-Serial driver detected: {names}")

    def _on_port_changed(self, idx: int):
        port = self.combo_ports.currentData()
        if port:
            self.probe_board_hardware()

    def probe_board_hardware(self):
        """Send quick serial ping/status to board to display exact firmware state."""
        port = self.combo_ports.currentData()
        if not port:
            return

        self.lbl_fw_status.setText("Probing serial...")
        info = probe_esp32_board(port)

        if info.get("installed"):
            status_text = "✓ Remote PC Firmware v1.0.0 Installed & Running"
            self.lbl_fw_status.setText(status_text)
            self.lbl_fw_status.setStyleSheet("color: #16A34A; font-weight: 700; font-size: 12px;")

            if info.get("wifi_connected"):
                ip_str = info.get("local_ip", "")
                self.lbl_wifi_status.setText(f"Connected (IP: {ip_str})")
                self.lbl_wifi_status.setStyleSheet("color: #16A34A; font-weight: 600; font-size: 12px;")
            elif info.get("status") == "unconfigured":
                self.lbl_wifi_status.setText("Unconfigured (Enter Wi-Fi details below)")
                self.lbl_wifi_status.setStyleSheet(f"color: {self.theme.badge_amber_fg}; font-weight: 600; font-size: 12px;")
            else:
                self.lbl_wifi_status.setText("Wi-Fi Connecting or disconnected")
                self.lbl_wifi_status.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")

            if info.get("mqtt_connected"):
                self.lbl_esp_status_text.setText("Cloud Broker: Connected & Online")
                self.lbl_esp_status_text.setStyleSheet("color: #16A34A; font-weight: 600; font-size: 12px;")

            self.txt_log.appendPlainText(f"[Serial Probe] Board on {port} responded: {info.get('raw')}")
        else:
            self.lbl_fw_status.setText("⚠️ Firmware Not Detected (Board needs flashing)")
            self.lbl_fw_status.setStyleSheet(f"color: {self.theme.badge_amber_fg}; font-weight: 600; font-size: 12px;")
            self.lbl_wifi_status.setText("Unknown (Firmware not running)")
            self.lbl_wifi_status.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")

    def check_online_status(self):
        """Check cloud broker for ESP32 online retained status."""
        if not self.secrets_file.exists():
            self.lbl_esp_status_text.setText("Broker credentials not found.")
            return

        try:
            with open(self.secrets_file, "r", encoding="utf-8") as f:
                creds = json.load(f)
            host = creds.get("host")
            port = creds.get("port", 8883)
            ca_path = str(self.ca_file) if self.ca_file.exists() else None
            # Mosquitto topic ACL permits role 'laptop' to read nexwake/+/esp/status.
            # Use laptop credentials to check cloud broker status.
            user_info = creds.get("users", {}).get("laptop", {}) or creds.get("users", {}).get("pcagent", {})
            username = user_info.get("username", "laptop")
            password = user_info.get("password", "")

            is_online = verify_esp32_online_mqtt(
                host=host,
                port=port,
                ca_path=ca_path,
                username=username,
                password=password,
                device_id="default",
                timeout=1.5
            )

            if is_online:
                self.lbl_esp_status_text.setText("Cloud Broker: Online & Reporting")
                self.lbl_esp_status_text.setStyleSheet("color: #16A34A; font-weight: 600; font-size: 12px;")
            else:
                self.lbl_esp_status_text.setText("Cloud Broker: Offline / Not Connected")
                self.lbl_esp_status_text.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")
        except Exception as e:
            self.lbl_esp_status_text.setText(f"Cloud Broker Check error: {e}")

    def _flash_firmware(self):
        port = self.combo_ports.currentData()
        if not port:
            QMessageBox.warning(self, "No Port Selected", "Please connect and select an ESP32 COM port first.")
            return

        if not self.firmware_bin or not self.firmware_bin.exists():
            for b in [
                WORKSPACE_DIR / "firmware" / "bin" / "firmware.bin",
                WORKSPACE_DIR / "firmware" / "bin" / "esp32_firmware.ino.merged.bin",
                Path.cwd() / "firmware" / "bin" / "firmware.bin",
                WORKSPACE_DIR / "pc_app" / "firmware" / "bin" / "firmware.bin"
            ]:
                if b.exists():
                    self.firmware_bin = b
                    break

        if not self.firmware_bin or not self.firmware_bin.exists():
            QMessageBox.critical(self, "Firmware Not Found", f"Could not find firmware binary at:\n{self.firmware_bin}")
            return

        self.btn_flash.setEnabled(False)
        self.btn_provision.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)

        self.txt_log.appendPlainText(f"[Flasher] Starting firmware upload to {port} using {self.firmware_bin.name}...")

        # Run non-blocking flashing in QThread
        self._worker = ESP32Worker(mode="flash", port=port, firmware_bin=self.firmware_bin)
        self._worker.log_line.connect(self._on_worker_log)
        self._worker.progress.connect(self.progress_bar.setValue)
        self._worker.finished_signal.connect(self._on_flash_finished)
        self._worker.start()

    def _on_worker_log(self, line: str):
        self.txt_log.appendPlainText(line)

    def _on_flash_finished(self, ok: bool, msg: str):
        self.btn_flash.setEnabled(True)
        self.btn_provision.setEnabled(True)
        self.progress_bar.setVisible(False)

        if ok:
            self.txt_log.appendPlainText("[Flasher] ✓ Firmware flashed successfully!")
            self.probe_board_hardware()
            QMessageBox.information(
                self,
                "Flashing Complete",
                "Firmware flashed successfully!\n\n"
                "Now enter your 2.4 GHz Wi-Fi details below and click 'Provision ESP32 over Serial'."
            )
        else:
            self.txt_log.appendPlainText(f"[Flasher] ✗ Flashing failed: {msg}")
            QMessageBox.critical(
                self,
                "Flashing Failed",
                f"esptool error:\n{msg}\n\nTip: Hold the physical BOOT button on the ESP32 while clicking Flash, then release it once flashing starts."
            )

    def _provision_board(self):
        port = self.combo_ports.currentData()
        if not port:
            QMessageBox.warning(self, "No Port", "Select an ESP32 COM port.")
            return

        ssid = self.txt_ssid.text().strip()
        wpass = self.txt_wpass.text().strip()
        mac = self.txt_mac.text().strip()

        if not ssid:
            QMessageBox.warning(self, "Missing SSID", "Please enter your 2.4 GHz Wi-Fi SSID.")
            return

        if not self.secrets_file.exists():
            QMessageBox.warning(self, "No Credentials", "Broker credentials file not found.")
            return

        with open(self.secrets_file, "r", encoding="utf-8") as f:
            creds = json.load(f)

        host = creds.get("host")
        port_num = creds.get("port", 8883)
        esp_user = creds.get("users", {}).get("esp32", {})
        esp_pass = esp_user.get("password", "")

        ca_content = ""
        if self.ca_file.exists():
            try:
                with open(self.ca_file, "r", encoding="utf-8") as f:
                    ca_content = f.read().strip()
            except Exception:
                pass

        payload = {
            "cmd": "provision",
            "wifi_ssid": ssid,
            "wifi_pass": wpass,
            "broker_host": host,
            "broker_port": int(port_num),
            "username": "esp32",
            "password": esp_pass,
            "pc_mac": mac,
            "device_id": "default",
            "ca_cert": ca_content
        }

        self.btn_flash.setEnabled(False)
        self.btn_provision.setEnabled(False)
        self.txt_log.appendPlainText(f"[Provisioning] Connecting over serial ({port}) to configure Wi-Fi and MQTT...")

        # Run non-blocking provisioning in QThread
        self._worker = ESP32Worker(mode="provision", port=port, payload=payload)
        self._worker.log_line.connect(self._on_worker_log)
        self._worker.finished_signal.connect(self._on_provision_finished)
        self._worker.start()

    def _on_provision_finished(self, ok: bool, msg: str):
        self.btn_flash.setEnabled(True)
        self.btn_provision.setEnabled(True)

        if ok:
            self.txt_log.appendPlainText("[Provisioning] ✓ ESP32 configured and saved to NVS!")
            QMessageBox.information(
                self,
                "Provisioning Succeeded",
                "ESP32 successfully provisioned with Wi-Fi and broker credentials!\n\n"
                "The board is now rebooting and connecting to your Wi-Fi router."
            )
            time.sleep(2)
            self.probe_board_hardware()
            self.check_online_status()
        else:
            self.txt_log.appendPlainText(f"[Provisioning] ✗ Provisioning failed: {msg}")
            QMessageBox.critical(
                self,
                "Provisioning Failed",
                f"Serial provisioning error:\n{msg}\n\nTip: Press the physical RST / EN button on the ESP32 once to reboot it, then retry."
            )

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_check_online.setIcon(get_svg_icon("refresh", color=theme.text_primary, size=13))
        self.btn_flash.setIcon(get_svg_icon("zap", color=theme.accent_text, size=16))
        self.btn_provision.setIcon(get_svg_icon("zap", color=theme.accent_text, size=16))
        self.badges_frame.setStyleSheet(
            f"#StatusBadgesFrame {{ background-color: {theme.bg_sidebar}; border: 1px solid {theme.border}; border-radius: 8px; }}"
        )
        self.lbl_fw_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {theme.text_primary};")
        self.lbl_wifi_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {theme.text_primary};")
        self.lbl_mqtt_hdr.setStyleSheet(f"font-weight: 600; font-size: 12px; min-width: 130px; color: {theme.text_primary};")
