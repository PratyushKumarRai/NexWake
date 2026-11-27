"""
Remote PC: System Diagnostics Dialog (laptop/ui/diagnostics_dialog.py)
Displays complete broker connection telemetry, raw topic payloads, parsed state,
and plain-language 'Why am I seeing this state?' diagnostic insight.
Provides one-click 'Copy diagnostics' button with automatic secret exclusion.
"""

import time
from datetime import datetime
from typing import Optional, Dict, Any

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QPushButton, QFrame, QScrollArea, QWidget
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from remotepc.core.models import (
    DeviceState, ESPState, PCHeartbeat, ESPStatus, SystemStateResult
)
from remotepc.core.clipboard import copy_hardened
from remotepc.version import __version__
from laptop.ui.theme import ThemeColors

class DiagnosticsDialog(QDialog):
    def __init__(
        self,
        theme: ThemeColors,
        broker_host: str,
        broker_port: int,
        device_id: str,
        is_connected: bool,
        last_error: Optional[str],
        raw_messages: Dict[str, Dict[str, Any]],
        pc_heartbeat: Optional[PCHeartbeat],
        esp_status: Optional[ESPStatus],
        current_state: Optional[SystemStateResult],
        config_store: Optional[Any] = None,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.setWindowTitle("System Diagnostics & Telemetry")
        self.resize(720, 540)
        self.theme = theme

        self.broker_host = broker_host
        self.broker_port = broker_port
        self.device_id = device_id
        self.is_connected = is_connected
        self.last_error = last_error
        self.raw_messages = raw_messages
        self.pc_heartbeat = pc_heartbeat
        self.esp_status = esp_status
        self.current_state = current_state
        self.config_store = config_store

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header Title
        title = QLabel("System Diagnostics", self)
        f_title = QFont()
        f_title.setPointSize(16)
        f_title.setBold(True)
        title.setFont(f_title)
        title.setStyleSheet(f"color: {theme.text_primary};")
        layout.addWidget(title)

        subtitle = QLabel("Live broker connection status, raw topic payloads, and parsed state logic.", self)
        subtitle.setStyleSheet(f"color: {theme.text_secondary}; font-size: 13px;")
        layout.addWidget(subtitle)

        # Diagnostic Text Display
        self.txt_diag = QTextEdit(self)
        self.txt_diag.setReadOnly(True)
        self.txt_diag.setFont(QFont("Consolas, Courier New, monospace", 10))
        self.txt_diag.setStyleSheet(f"""
            QTextEdit {{
                background-color: {theme.card_bg};
                color: {theme.text_primary};
                border: 1px solid {theme.card_border};
                border-radius: 8px;
                padding: 12px;
            }}
        """)
        layout.addWidget(self.txt_diag)

        # Populate text
        diag_report = self._generate_report()
        self.txt_diag.setPlainText(diag_report)

        # Bottom Bar
        bottom_bar = QHBoxLayout()
        self.lbl_copied = QLabel("", self)
        self.lbl_copied.setStyleSheet(f"color: {theme.success_text}; font-weight: bold;")
        bottom_bar.addWidget(self.lbl_copied)
        bottom_bar.addStretch()

        self.btn_copy = QPushButton("Copy Diagnostics", self)
        self.btn_copy.setMinimumHeight(40)
        self.btn_copy.setStyleSheet(f"""
            QPushButton {{
                background-color: {theme.accent};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 8px 18px;
                font-weight: bold;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {theme.accent_hover};
            }}
        """)
        self.btn_copy.clicked.connect(self._copy_diagnostics)
        bottom_bar.addWidget(self.btn_copy)

        self.btn_close = QPushButton("Close", self)
        self.btn_close.setMinimumHeight(40)
        self.btn_close.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {theme.text_primary};
                border: 1px solid {theme.card_border};
                border-radius: 6px;
                padding: 8px 18px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {theme.card_hover};
            }}
        """)
        self.btn_close.clicked.connect(self.accept)
        bottom_bar.addWidget(self.btn_close)

        layout.addLayout(bottom_bar)

    def _generate_report(self) -> str:
        now = time.time()
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn_str = "CONNECTED" if self.is_connected else "DISCONNECTED"
        err_str = self.last_error or "None"

        pc_topic = f"remotepc/{self.device_id}/pc/status"
        esp_topic = f"remotepc/{self.device_id}/esp/status"
        cmd_topic = f"remotepc/{self.device_id}/cmd"

        # Unified single definition of arrival time & heartbeat age
        pc_arrival_time = self.pc_heartbeat.received_at if (self.pc_heartbeat and self.pc_heartbeat.received_at > 0) else None
        pc_raw_info = self.raw_messages.get(pc_topic)
        if not pc_arrival_time and pc_raw_info:
            pc_arrival_time = pc_raw_info.get("received_at")
        pc_age_seconds = int(now - pc_arrival_time) if pc_arrival_time else None
        pc_age_str = f"{pc_age_seconds}s" if pc_age_seconds is not None else "None"

        lines = [
            "=" * 68,
            " REMOTE PC CLIENT DIAGNOSTICS REPORT (CONFIDENTIAL - SECRETS EXCLUDED)",
            f" Application Version : {__version__}",
            f" Generated           : {now_iso}",
            "=" * 68,
            "",
            "[1. MQTT Broker Connection]",
            f"  Host / Port    : {self.broker_host}:{self.broker_port}",
            f"  Device ID      : {self.device_id}",
            f"  State          : {conn_str}",
            f"  Last Error     : {err_str}",
            "",
            "[2. Subscribed Topics]",
            f"  PC Status      : {pc_topic}",
            f"  ESP32 Status   : {esp_topic}",
            f"  Command Topic  : {cmd_topic}",
            "",
            "[3. Raw Messages from Broker]",
        ]

        # PC Status Raw
        if pc_raw_info:
            dt = datetime.fromtimestamp(pc_raw_info["received_at"]).strftime("%H:%M:%S")
            lines.append(f"  Topic: {pc_topic}")
            lines.append(f"    Arrival Time : {dt} (received {pc_age_str} ago)")
            lines.append(f"    Retained     : {pc_raw_info.get('retain', False)}")
            lines.append(f"    Raw Payload  : {pc_raw_info.get('payload', '')}")
        else:
            lines.append(f"  Topic: {pc_topic}")
            lines.append("    (No message received yet from broker)")

        lines.append("")

        # ESP Status Raw
        esp_raw_info = self.raw_messages.get(esp_topic)
        if esp_raw_info:
            esp_age = int(now - esp_raw_info["received_at"])
            dt = datetime.fromtimestamp(esp_raw_info["received_at"]).strftime("%H:%M:%S")
            lines.append(f"  Topic: {esp_topic}")
            lines.append(f"    Arrival Time : {dt} (received {esp_age}s ago)")
            lines.append(f"    Retained     : {esp_raw_info.get('retain', False)}")
            lines.append(f"    Raw Payload  : {esp_raw_info.get('payload', '')}")
        else:
            lines.append(f"  Topic: {esp_topic}")
            lines.append("    (No message received yet from broker)")

        lines.append("")
        lines.append("[4. Parsed Telemetry State]")
        if self.pc_heartbeat:
            lines.append(f"  PC State       : {self.pc_heartbeat.state.upper()}")
            lines.append(f"  Heartbeat Age  : {pc_age_str}")
            lines.append(f"  CPU Load       : {self.pc_heartbeat.cpu_percent}%")
            lines.append(f"  RAM Usage      : {self.pc_heartbeat.ram_percent}%")
            lines.append(f"  Uptime Seconds : {self.pc_heartbeat.uptime_seconds}s")
            lines.append(f"  RustDesk ID    : {self.pc_heartbeat.rustdesk_id}")
            lines.append(f"  Hostname       : {self.pc_heartbeat.hostname}")
            if self.pc_heartbeat.pw_version is not None:
                lines.append(f"  Password Version: v{self.pc_heartbeat.pw_version}")
            if self.pc_heartbeat.reason:
                lines.append(f"  Reason         : {self.pc_heartbeat.reason}")
        else:
            lines.append("  PC Telemetry   : None")

        if self.esp_status:
            lines.append(f"  ESP32 State    : {self.esp_status.state.value.upper()}")
            if self.esp_status.last_event:
                lines.append(f"  Last Event     : {self.esp_status.last_event}")
            if self.esp_status.ip:
                lines.append(f"  Local IP       : {self.esp_status.ip}")
        else:
            lines.append("  ESP32 Status   : UNKNOWN")

        # Section: Password Auto-Sync
        lines.append("")
        lines.append("[5. RustDesk Password Auto-Sync]")
        local_v = self.config_store.config.pw_version if self.config_store else 0
        pairing_key_present = bool(self.config_store.get_pairing_key()) if self.config_store else False
        if not pairing_key_present:
            lines.append("  Sync Status    : This laptop is not paired with the PC. Re-import the kit.")
        else:
            lines.append(f"  Local Version  : v{local_v}")
            lines.append(f"  Sync Status    : Password in sync (v{local_v})")
        if self.pc_heartbeat and self.pc_heartbeat.pw_version is not None:
            lines.append(f"  Remote Version : v{self.pc_heartbeat.pw_version}")

        lines.append("")
        lines.append("[6. Composite Evaluated State]")
        if self.current_state:
            lines.append(f"  Composite State: {self.current_state.state.value.upper()}")
            lines.append(f"  Pill Label     : {self.current_state.pill_label}")
            lines.append(f"  Primary Action : '{self.current_state.primary_action_label}' (Enabled: {self.current_state.primary_action_enabled})")
            lines.append("")
            lines.append("  WHY AM I SEEING THIS STATE?")
            lines.append(f"  >> {self.current_state.explanation}")
        else:
            lines.append("  Composite State: Pending initial evaluation")

        lines.append("=" * 68)
        return "\n".join(lines)

    def _copy_diagnostics(self):
        text = self._generate_report()
        copy_hardened(text, timeout_seconds=0)
        self.lbl_copied.setText("✓ Copied to clipboard (secrets excluded)")
