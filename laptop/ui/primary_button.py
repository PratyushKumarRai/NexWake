"""
Remote PC: Dynamic Primary Action Button (laptop/ui/primary_button.py)
State-adaptive action button featuring:
- Dynamic labels: "Connect", "Wake and connect", "Cancel", "Try wake anyway"
- Minimum 56px height with bold 16px font and prominent visual hierarchy
- 3-step waking progress indicator (Sending wake -> Waiting for PC -> Starting session)
- Elapsed timer countdown (e.g. 00:14 / 03:00)
- Contextual warning/hint banner
"""

from typing import Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QProgressBar
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from remotepc.core.models import DeviceState, WakeStep, SystemStateResult
from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_pixmap, get_svg_icon

class PrimaryActionButton(QWidget):
    action_clicked = Signal()
    connect_anyway_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Buttons Container (Main Action + Connect Anyway)
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        # Primary Button (Min 56px height, 16px bold label)
        self.btn = QPushButton("Wake and connect", self)
        self.btn.setMinimumHeight(56)
        font_btn = QFont()
        font_btn.setPointSize(16)
        font_btn.setBold(True)
        self.btn.setFont(font_btn)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.clicked.connect(self.action_clicked.emit)

        # Connect Anyway Button (Offered when PC is Off, Unknown, Not Responding, or Waking)
        self.btn_connect_anyway = QPushButton("Connect anyway", self)
        self.btn_connect_anyway.setMinimumHeight(56)
        self.btn_connect_anyway.setMinimumWidth(180)
        font_ca = QFont()
        font_ca.setPointSize(14)
        font_ca.setBold(True)
        self.btn_connect_anyway.setFont(font_ca)
        self.btn_connect_anyway.setProperty("class", "btn-secondary")
        self.btn_connect_anyway.setCursor(Qt.PointingHandCursor)
        self.btn_connect_anyway.clicked.connect(self.connect_anyway_clicked.emit)

        btn_layout.addWidget(self.btn, stretch=2)
        btn_layout.addWidget(self.btn_connect_anyway, stretch=1)

        # Progress / Steps Container (Visible only during Waking state)
        self.progress_container = QWidget(self)
        prog_layout = QVBoxLayout(self.progress_container)
        prog_layout.setContentsMargins(0, 4, 0, 4)
        prog_layout.setSpacing(6)

        # Timer & Step Status row
        top_row = QHBoxLayout()
        self.step_label = QLabel("Sending wake command to ESP32...", self)
        font_step = QFont()
        font_step.setPointSize(12)
        font_step.setBold(True)
        self.step_label.setFont(font_step)

        self.timer_label = QLabel("0s / 180s", self)
        font_timer = QFont("Consolas, Courier New, monospace", 12)
        font_timer.setBold(True)
        self.timer_label.setFont(font_timer)

        top_row.addWidget(self.step_label)
        top_row.addStretch()
        top_row.addWidget(self.timer_label)

        # Visual 3-step progress bar
        self.prog_bar = QProgressBar(self)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setValue(10)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setFixedHeight(10)

        prog_layout.addLayout(top_row)
        prog_layout.addWidget(self.prog_bar)
        self.progress_container.setVisible(False)

        # 60s+ Waking Advisory Banner
        self.banner_connect_anyway = QLabel("The PC may already be on (the agent may be slow to start). Try Connect anyway.", self)
        self.banner_connect_anyway.setWordWrap(True)
        self.banner_connect_anyway.setAlignment(Qt.AlignCenter)
        self.banner_connect_anyway.setVisible(False)

        # Hint / Advisory Banner
        self.hint_label = QLabel("", self)
        self.hint_label.setWordWrap(True)
        self.hint_label.setAlignment(Qt.AlignCenter)
        font_hint = QFont()
        font_hint.setPointSize(12)
        self.hint_label.setFont(font_hint)
        self.hint_label.setVisible(False)

        layout.addLayout(btn_layout)
        layout.addWidget(self.banner_connect_anyway)
        layout.addWidget(self.progress_container)
        layout.addWidget(self.hint_label)

    def update_state(self, result: SystemStateResult, theme: ThemeColors, cached_rd_id: Optional[str] = None):
        self.btn.setText(result.primary_action_label)
        self.btn.setEnabled(result.primary_action_enabled)

        # Configure "Connect anyway" button
        if result.state == DeviceState.ON:
            self.btn_connect_anyway.setVisible(False)
        else:
            self.btn_connect_anyway.setVisible(True)
            self.btn_connect_anyway.setIcon(get_svg_icon("desktop", color=theme.text_primary, size=18))
            has_id = bool(cached_rd_id and cached_rd_id != "unknown")
            self.btn_connect_anyway.setEnabled(has_id)
            if has_id:
                self.btn_connect_anyway.setToolTip(f"Open RustDesk directly using cached ID '{cached_rd_id}'.")
            else:
                self.btn_connect_anyway.setToolTip("Connect anyway requires a saved RustDesk ID. It will be available once the PC reports at least once.")

        # Button Styling
        if result.state == DeviceState.WAKING:
            self.btn.setProperty("class", "btn-danger")
            self.btn.setIcon(get_svg_icon("power", color=theme.danger_text, size=20))
            self.progress_container.setVisible(True)

            # Update progression details
            detail = result.wake_progress_detail or "Waking desktop PC..."
            self.step_label.setText(detail)
            self.step_label.setStyleSheet(f"color: {theme.text_primary};")

            pct = min(90, int((result.elapsed_seconds / max(1, result.timeout_seconds)) * 80) + 15)
            if result.wake_step == WakeStep.STARTING_SESSION:
                pct = 100
            self.prog_bar.setValue(pct)

            # Timer label: e.g. "34s / 180s"
            self.timer_label.setText(f"{result.elapsed_seconds}s / {result.timeout_seconds}s")
            self.timer_label.setStyleSheet(f"color: {theme.accent};")

            # 60s+ banner
            if result.show_connect_anyway_banner:
                self.banner_connect_anyway.setStyleSheet(
                    f"background-color: {theme.warning_bg}; color: {theme.warning_text}; "
                    f"border: 1px solid {theme.card_border}; border-radius: 6px; padding: 10px; font-weight: 600; font-size: 13px;"
                )
                self.banner_connect_anyway.setVisible(True)
            else:
                self.banner_connect_anyway.setVisible(False)
        else:
            self.progress_container.setVisible(False)
            self.banner_connect_anyway.setVisible(False)
            self.btn.setProperty("class", "btn-primary")

            if result.state == DeviceState.ON:
                self.btn.setIcon(get_svg_icon("monitor", color=theme.accent_text, size=20))
            elif result.state == DeviceState.OFF:
                self.btn.setIcon(get_svg_icon("zap", color=theme.accent_text, size=20))
            elif result.state == DeviceState.NOT_RESPONDING:
                self.btn.setIcon(get_svg_icon("alert_triangle", color=theme.accent_text, size=20))
            else:
                self.btn.setIcon(get_svg_icon("help_circle", color=theme.accent_text, size=20))

        # Refresh style
        self.btn.style().unpolish(self.btn)
        self.btn.style().polish(self.btn)
        self.btn_connect_anyway.style().unpolish(self.btn_connect_anyway)
        self.btn_connect_anyway.style().polish(self.btn_connect_anyway)

        # Hint text
        if result.hint_text and result.state != DeviceState.WAKING:
            self.hint_label.setText(result.hint_text)
            self.hint_label.setStyleSheet(f"color: {theme.text_secondary}; padding: 6px 12px; font-size: 13px;")
            self.hint_label.setVisible(True)
        else:
            self.hint_label.setVisible(False)
