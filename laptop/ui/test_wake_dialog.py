"""
Remote PC: Guided Test Wake Dialog (laptop/ui/test_wake_dialog.py)
Walks the user through physical verification of the Wake-on-LAN chain:
1. Instruction to shut down the desktop PC fully
2. Trigger wake packet
3. Monitors live heartbeat and verifies whether PC came back online
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QFrame
)
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QFont

from remotepc.core.models import WakeStep
from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_icon

class TestWakeDialog(QDialog):
    trigger_wake_requested = Signal()

    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.setWindowTitle("Test Wake Verification")
        self.setFixedSize(480, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        card = QFrame(self)
        card.setProperty("class", "card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(12)

        self.title_label = QLabel("Guided Wake-on-LAN Test", card)
        font_t = QFont()
        font_t.setPointSize(16)
        font_t.setBold(True)
        self.title_label.setFont(font_t)

        self.step_label = QLabel("Step 1 of 3: Power Down Target PC", card)
        font_s = QFont()
        font_s.setPointSize(12)
        font_s.setBold(True)
        self.step_label.setFont(font_s)
        self.step_label.setStyleSheet(f"color: {theme.accent};")

        self.instruction_label = QLabel(
            "1. On your desktop PC, click Start -> Power -> Shut down (or run 'shutdown /s /t 0').\n\n"
            "2. Ensure the PC is completely powered off (fans stopped).\n\n"
            "3. Once the PC is off, click 'Send Wake Signal' below.",
            card
        )
        self.instruction_label.setWordWrap(True)
        font_i = QFont()
        font_i.setPointSize(11)
        self.instruction_label.setFont(font_i)

        self.prog_bar = QProgressBar(card)
        self.prog_bar.setRange(0, 100)
        self.prog_bar.setValue(0)
        self.prog_bar.setFixedHeight(8)
        self.prog_bar.setTextVisible(False)
        self.prog_bar.setVisible(False)

        card_layout.addWidget(self.title_label)
        card_layout.addWidget(self.step_label)
        card_layout.addWidget(self.instruction_label)
        card_layout.addWidget(self.prog_bar)

        layout.addWidget(card)

        # Bottom Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_cancel = QPushButton("Close", self)
        self.btn_cancel.setProperty("class", "btn-secondary")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_action = QPushButton("Send Wake Signal", self)
        self.btn_action.setProperty("class", "btn-primary")
        self.btn_action.clicked.connect(self._on_action_clicked)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_action)
        layout.addLayout(btn_layout)

        self._current_step = 1

    def _on_action_clicked(self):
        if self._current_step == 1:
            # Transition to Step 2: Triggering Wake
            self._current_step = 2
            self.step_label.setText("Step 2 of 3: Transmitting Magic Packet")
            self.instruction_label.setText("Sending Wake-on-LAN command to ESP32 over secure TLS...")
            self.prog_bar.setVisible(True)
            self.prog_bar.setValue(35)
            self.btn_action.setEnabled(False)

            self.trigger_wake_requested.emit()

            # Move to waiting step
            QTimer.singleShot(1500, self._transition_to_waiting)
        elif self._current_step == 3:
            # Completed or retry
            self.accept()

    def _transition_to_waiting(self):
        self._current_step = 2
        self.step_label.setText("Step 3 of 3: Waiting for PC to Boot")
        self.instruction_label.setText(
            "Wake packet broadcasted by ESP32.\n"
            "Waiting for Windows to boot and the background reporter to send a fresh heartbeat...\n"
            "Observe your desktop PC's power LED and fans."
        )
        self.prog_bar.setValue(70)

    def on_pc_booted(self):
        """Called if PC reported online during test."""
        self._current_step = 3
        self.step_label.setText("✓ Test Succeeded: PC Came Back Online!")
        self.step_label.setStyleSheet(f"color: {self.theme.success_text};")
        self.instruction_label.setText(
            "Success! The desktop PC woke from shutdown and is now transmitting live telemetry.\n"
            "Wake-on-LAN chain is fully verified."
        )
        self.prog_bar.setValue(100)
        self.btn_action.setText("Finish")
        self.btn_action.setEnabled(True)

    def on_timeout(self, error_msg: str):
        """Called if wake timed out."""
        self._current_step = 3
        self.step_label.setText("✕ Test Inconclusive: PC Did Not Respond")
        self.step_label.setStyleSheet(f"color: {self.theme.danger_text};")
        self.instruction_label.setText(
            f"What happened:\n{error_msg}\n\n"
            "What to do next:\n"
            "- Verify target PC is connected to Ethernet with link light blinking.\n"
            "- Confirm BIOS Wake-on-LAN is enabled on Mercury H81 motherboard."
        )
        self.prog_bar.setValue(0)
        self.btn_action.setText("Close")
        self.btn_action.setEnabled(True)
