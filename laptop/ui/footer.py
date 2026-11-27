"""
Remote PC: Footer Component (laptop/ui/footer.py)
Displays ESP32 hardware status, guided Test Wake launcher button, Diagnostics, and Settings gear.
"""

import time
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QLabel, QFrame
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from remotepc.core.models import ESPStatus, ESPState
from remotepc.version import __version__
from laptop.ui.theme import ThemeColors
from laptop.ui.status_pill import StatusPill
from laptop.ui.icons import get_svg_icon

class FooterWidget(QWidget):
    test_wake_requested = Signal()
    settings_requested = Signal()
    diagnostics_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 8, 0, 0)
        main_layout.setSpacing(10)

        # Left: ESP32 status pill
        self.esp_pill = StatusPill(self, is_large=False)

        # Right Actions
        self.btn_diagnostics = QPushButton("Diagnostics", self)
        self.btn_diagnostics.setProperty("class", "btn-secondary")
        self.btn_diagnostics.setCursor(Qt.PointingHandCursor)
        self.btn_diagnostics.setToolTip("View detailed broker telemetry and topic data")
        self.btn_diagnostics.clicked.connect(self.diagnostics_requested.emit)

        self.btn_test_wake = QPushButton("Test Wake", self)
        self.btn_test_wake.setProperty("class", "btn-secondary")
        self.btn_test_wake.setCursor(Qt.PointingHandCursor)
        self.btn_test_wake.clicked.connect(self.test_wake_requested.emit)

        self.btn_settings = QPushButton(self)
        self.btn_settings.setProperty("class", "btn-secondary")
        self.btn_settings.setFixedSize(36, 36)
        self.btn_settings.setCursor(Qt.PointingHandCursor)
        self.btn_settings.setToolTip("Settings & Connection Details")
        self.btn_settings.clicked.connect(self.settings_requested.emit)

        self.lbl_version = QLabel(f"v{__version__}", self)
        self.lbl_version.setStyleSheet("color: #888888; font-size: 11px;")
        self.lbl_version.setAlignment(Qt.AlignVCenter)

        main_layout.addWidget(self.esp_pill, alignment=Qt.AlignVCenter)
        main_layout.addStretch()
        main_layout.addWidget(self.lbl_version, alignment=Qt.AlignVCenter)
        main_layout.addWidget(self.btn_diagnostics)
        main_layout.addWidget(self.btn_test_wake)
        main_layout.addWidget(self.btn_settings)

    def update_esp_status(self, esp: ESPStatus, theme: ThemeColors):
        if not esp or esp.state == ESPState.UNKNOWN:
            label = "ESP32: Status Pending"
            style = "neutral"
            icon = "radio"
        elif esp.state == ESPState.ONLINE:
            if esp.last_event == "wake_sent":
                label = "ESP32: Online · Wake Sent"
            else:
                label = "ESP32: Online (Ready)"
            style = "success"
            icon = "check_circle"
        else:
            label = "ESP32: Offline (Broker LWT)"
            style = "danger"
            icon = "wifi_off"

        self.esp_pill.set_state(label=label, style=style, icon_name=icon, theme=theme)

        # Refresh icons
        self.btn_diagnostics.setIcon(get_svg_icon("activity", color=theme.text_primary, size=16))
        self.btn_test_wake.setIcon(get_svg_icon("zap", color=theme.text_primary, size=16))
        self.btn_settings.setIcon(get_svg_icon("gear", color=theme.text_primary, size=18))
