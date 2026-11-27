"""
Remote PC: Guided Test Wake Page (pc_app/ui/pages/test_wake_page.py)
Provides guided physical test steps and boot verification telemetry.
"""

import time
import subprocess
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox
)
from PySide6.QtCore import Qt

from remotepc.core.process_utils import run_silent

import psutil
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap

class TestWakePage(QWidget):
    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme

        self._init_ui()
        self.refresh_vitals()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title
        header_title = QLabel("Guided Physical Wake Test", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        main_layout.addWidget(header_title)

        # Overview Description
        lbl_desc = QLabel(
            "This guided procedure tests the complete Wake-on-LAN chain from full ACPI S5 shutdown. "
            "Follow the steps below to verify your motherboard BIOS, network adapter PHY, and ESP32 hardware.",
            self
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        main_layout.addWidget(lbl_desc)

        # Guided Steps Container
        steps_card = QFrame(self)
        steps_card.setObjectName("StepsCard")
        steps_layout = QVBoxLayout(steps_card)
        steps_layout.setContentsMargins(16, 16, 16, 16)
        steps_layout.setSpacing(12)

        steps = [
            ("Step 1: Check ESP32 Deployment", "Ensure the ESP32 is connected to a dedicated USB wall charger on the same router/subnet as this PC and showing Online status."),
            ("Step 2: Shut Down Desktop PC", "Shut down this PC completely using the button below or Windows Start -> Shut Down. Do not unplug the PC power cord."),
            ("Step 3: Trigger Wake from Laptop", "On your laptop (connected to Wi-Fi or phone hotspot), open Remote PC Dashboard and click 'Wake and connect'."),
            ("Step 4: Magic Packet & Boot", "The ESP32 broadcasts a magic packet. Motherboard PCIe power activates, fans spin up, and Windows starts."),
            ("Step 5: Automated Telemetry & Session", "The boot-time SYSTEM agent reports 'On' before anyone signs in, and RustDesk opens the Windows sign-in screen.")
        ]

        for num_label, text in steps:
            row = QHBoxLayout()
            row.setSpacing(10)
            badge = QLabel(self)
            badge.setPixmap(get_svg_pixmap("check_circle", color=self.theme.accent, size=16))
            badge.setFixedSize(20, 20)

            step_box = QVBoxLayout()
            step_box.setSpacing(2)
            lbl_step_num = QLabel(num_label, steps_card)
            lbl_step_num.setStyleSheet("font-weight: 700; font-size: 13px;")
            lbl_step_text = QLabel(text, steps_card)
            lbl_step_text.setStyleSheet(f"color: {self.theme.text_muted}; font-size: 12px;")
            lbl_step_text.setWordWrap(True)
            step_box.addWidget(lbl_step_num)
            step_box.addWidget(lbl_step_text)

            row.addWidget(badge, alignment=Qt.AlignTop)
            row.addLayout(step_box, stretch=1)
            steps_layout.addLayout(row)

        main_layout.addWidget(steps_card)

        # Results & Shutdown Action Card
        action_card = QFrame(self)
        action_card.setObjectName("ActionCard")
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(14, 14, 14, 14)
        action_layout.setSpacing(10)

        # Current System Vitals
        self.lbl_vitals = QLabel("Reading system vitals...", action_card)
        self.lbl_vitals.setStyleSheet("font-weight: 500; font-size: 12px;")
        action_layout.addWidget(self.lbl_vitals)

        btn_row = QHBoxLayout()
        self.btn_shutdown = QPushButton("Shut Down PC Now for Wake Test", action_card)
        self.btn_shutdown.setProperty("class", "btn-danger")
        self.btn_shutdown.setIcon(get_svg_icon("power", color=self.theme.badge_red_fg, size=16))
        self.btn_shutdown.clicked.connect(self._confirm_shutdown)

        self.btn_refresh = QPushButton("Refresh Vitals", action_card)
        self.btn_refresh.setIcon(get_svg_icon("refresh", color=self.theme.text_primary, size=16))
        self.btn_refresh.clicked.connect(self.refresh_vitals)

        btn_row.addWidget(self.btn_shutdown)
        btn_row.addWidget(self.btn_refresh)
        btn_row.addStretch()
        action_layout.addLayout(btn_row)

        main_layout.addWidget(action_card)
        main_layout.addStretch()

    def refresh_vitals(self):
        try:
            boot_t = psutil.boot_time()
            boot_dt = datetime.fromtimestamp(boot_t).strftime("%Y-%m-%d %H:%M:%S")
            uptime_sec = int(time.time() - boot_t)
            hours, remainder = divmod(uptime_sec, 3600)
            minutes, seconds = divmod(remainder, 60)
            uptime_str = f"{hours}h {minutes}m {seconds}s"
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent

            self.lbl_vitals.setText(
                f"Current PC State: Active (Boot: {boot_dt} | Uptime: {uptime_str} | CPU: {cpu}% | RAM: {ram}%)"
            )
        except Exception as e:
            self.lbl_vitals.setText(f"System Vitals: Error reading vitals ({e})")

    def _confirm_shutdown(self):
        confirm = QMessageBox.question(
            self,
            "Confirm PC Shutdown for Wake Test",
            "What will happen:\n"
            "This will cleanly shut down this PC into ACPI S5.\n\n"
            "After shutdown, test waking it from your laptop or phone.\n\n"
            "Do you want to shut down now?",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            try:
                run_silent(["shutdown.exe", "/s", "/t", "5", "/c", "Remote PC Wake Test: Shutting down in 5s"], check=True)
                QMessageBox.information(
                    self,
                    "Shutting Down",
                    "The PC will shut down in 5 seconds. Use your laptop to wake it!"
                )
            except Exception as e:
                QMessageBox.critical(self, "Shutdown Error", f"Could not initiate shutdown: {e}")

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_refresh.setIcon(get_svg_icon("refresh", color=theme.text_primary, size=14))
        self.btn_shutdown.setIcon(get_svg_icon("power", color=theme.badge_red_fg, size=16))
