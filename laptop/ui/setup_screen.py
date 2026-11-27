"""
NexWake: Laptop First-Run Setup Wizard (laptop/ui/setup_screen.py)
Guided 2-Step Onboarding:
  Step 1: Welcome ("Welcome to NexWake", "Connect to your PC from anywhere", [Get Started])
  Step 2: Enter Pairing Code (Browse/Auto-detect .remotepc file, enter 8-character code, [Pair & Connect])
"""

import os
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QMessageBox, QFrame, QLineEdit, QStackedWidget
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from remotepc.core.config_store import ConfigStore
from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_pixmap, get_svg_icon


class SetupScreen(QWidget):
    setup_completed = Signal()
    manual_config_requested = Signal()

    def __init__(self, config_store: ConfigStore, parent=None):
        super().__init__(parent)
        self.config_store = config_store
        self.theme: Optional[ThemeColors] = None

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(40, 30, 40, 30)
        root_layout.setSpacing(0)

        # Centered container
        center_row = QHBoxLayout()
        center_row.addStretch()

        self.card = QFrame(self)
        self.card.setObjectName("SetupCard")
        self.card.setProperty("class", "card")
        self.card.setFixedWidth(560)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(36, 36, 36, 36)
        card_layout.setSpacing(20)

        # Internal 2-Step Stack
        self.stack = QStackedWidget(self.card)

        # =====================================================================
        # STEP 1: WELCOME
        # =====================================================================
        self.page_welcome = QWidget(self.stack)
        w_layout = QVBoxLayout(self.page_welcome)
        w_layout.setContentsMargins(0, 0, 0, 0)
        w_layout.setSpacing(18)
        w_layout.setAlignment(Qt.AlignCenter)

        # Brand Icon
        self.lbl_welcome_icon = QLabel(self.page_welcome)
        self.lbl_welcome_icon.setPixmap(get_svg_pixmap("zap", color="#2563EB", size=48))
        self.lbl_welcome_icon.setAlignment(Qt.AlignCenter)
        w_layout.addWidget(self.lbl_welcome_icon)

        # Titles
        self.lbl_welcome_title = QLabel("Welcome to NexWake", self.page_welcome)
        self.lbl_welcome_title.setAlignment(Qt.AlignCenter)
        self.lbl_welcome_title.setStyleSheet("font-size: 24px; font-weight: 800; letter-spacing: -0.5px;")
        w_layout.addWidget(self.lbl_welcome_title)

        self.lbl_welcome_subtitle = QLabel("Connect to your PC from anywhere", self.page_welcome)
        self.lbl_welcome_subtitle.setAlignment(Qt.AlignCenter)
        self.lbl_welcome_subtitle.setStyleSheet("font-size: 15px; font-weight: 600; color: #2563EB;")
        w_layout.addWidget(self.lbl_welcome_subtitle)

        self.lbl_welcome_desc = QLabel(
            "NexWake lets you monitor vitals, remotely wake via hardware, and access your "
            "desktop PC from anywhere with end-to-end security.\n\n"
            "Pairing takes less than 30 seconds using your encrypted .remotepc profile.",
            self.page_welcome
        )
        self.lbl_welcome_desc.setAlignment(Qt.AlignCenter)
        self.lbl_welcome_desc.setWordWrap(True)
        self.lbl_welcome_desc.setStyleSheet("font-size: 13px; color: #6B7280; line-height: 1.4;")
        w_layout.addWidget(self.lbl_welcome_desc)

        w_layout.addSpacing(10)

        # Get Started Button
        self.btn_get_started = QPushButton("Get Started →", self.page_welcome)
        self.btn_get_started.setProperty("class", "btn-primary")
        self.btn_get_started.setFixedHeight(46)
        self.btn_get_started.setCursor(Qt.PointingHandCursor)
        self.btn_get_started.setStyleSheet("font-size: 14px; font-weight: 700; border-radius: 8px;")
        self.btn_get_started.clicked.connect(self._go_to_step_2)
        w_layout.addWidget(self.btn_get_started)

        # Advanced options row
        adv_row = QHBoxLayout()
        self.btn_adv_manual = QPushButton("Configure Manually...", self.page_welcome)
        self.btn_adv_manual.setStyleSheet("background: transparent; border: none; color: #9CA3AF; font-size: 11px;")
        self.btn_adv_manual.setCursor(Qt.PointingHandCursor)
        self.btn_adv_manual.clicked.connect(self.manual_config_requested.emit)

        self.btn_adv_kit = QPushButton("Import Legacy Kit...", self.page_welcome)
        self.btn_adv_kit.setStyleSheet("background: transparent; border: none; color: #9CA3AF; font-size: 11px;")
        self.btn_adv_kit.setCursor(Qt.PointingHandCursor)
        self.btn_adv_kit.clicked.connect(self._handle_import_kit)

        adv_row.addWidget(self.btn_adv_manual)
        adv_row.addStretch()
        adv_row.addWidget(self.btn_adv_kit)
        w_layout.addLayout(adv_row)

        self.stack.addWidget(self.page_welcome)

        # =====================================================================
        # STEP 2: ENTER PAIRING CODE & FILE
        # =====================================================================
        self.page_pair = QWidget(self.stack)
        p_layout = QVBoxLayout(self.page_pair)
        p_layout.setContentsMargins(0, 0, 0, 0)
        p_layout.setSpacing(14)

        self.lbl_pair_title = QLabel("Step 2: Enter Pairing Code", self.page_pair)
        self.lbl_pair_title.setStyleSheet("font-size: 20px; font-weight: 700;")
        p_layout.addWidget(self.lbl_pair_title)

        self.lbl_pair_desc = QLabel(
            "Select your <b>.remotepc</b> pairing profile and enter the 8-character code "
            "displayed on your desktop PC screen.",
            self.page_pair
        )
        self.lbl_pair_desc.setWordWrap(True)
        self.lbl_pair_desc.setStyleSheet("font-size: 12px; color: #6B7280;")
        p_layout.addWidget(self.lbl_pair_desc)

        # File Selection Row
        file_box = QVBoxLayout()
        self.lbl_file = QLabel("Pairing Profile (.remotepc):", self.page_pair)
        self.lbl_file.setStyleSheet("font-weight: 600; font-size: 12px;")
        file_box.addWidget(self.lbl_file)

        file_row = QHBoxLayout()
        self.txt_pairing_path = QLineEdit(self.page_pair)
        self.txt_pairing_path.setPlaceholderText("Select .remotepc file...")
        self.btn_browse = QPushButton("Browse...", self.page_pair)
        self.btn_browse.clicked.connect(self._browse_pairing_file)

        file_row.addWidget(self.txt_pairing_path)
        file_row.addWidget(self.btn_browse)
        file_box.addLayout(file_row)
        p_layout.addLayout(file_box)

        # Pairing Code Box
        code_box = QVBoxLayout()
        self.lbl_code = QLabel("8-Character One-Time Pairing Code:", self.page_pair)
        self.lbl_code.setStyleSheet("font-weight: 600; font-size: 12px;")
        code_box.addWidget(self.lbl_code)

        self.txt_code = QLineEdit(self.page_pair)
        self.txt_code.setPlaceholderText("XXXX-XXXX")
        self.txt_code.setAlignment(Qt.AlignCenter)
        self.txt_code.setMaxLength(12)
        self.txt_code.setStyleSheet("""
            QLineEdit {
                font-size: 22px;
                font-weight: 800;
                font-family: 'Consolas', monospace;
                letter-spacing: 4px;
                padding: 10px;
                border: 2px solid #3B82F6;
                border-radius: 8px;
            }
        """)
        code_box.addWidget(self.txt_code)
        p_layout.addLayout(code_box)

        self.lbl_status = QLabel("", self.page_pair)
        self.lbl_status.setStyleSheet("font-size: 12px;")
        self.lbl_status.setAlignment(Qt.AlignCenter)
        p_layout.addWidget(self.lbl_status)

        p_layout.addStretch()

        # Action Buttons
        p_btn_row = QHBoxLayout()
        self.btn_pair_back = QPushButton("← Back", self.page_pair)
        self.btn_pair_back.clicked.connect(lambda: self.stack.setCurrentIndex(0))

        self.btn_pair_connect = QPushButton("Pair && Connect", self.page_pair)
        self.btn_pair_connect.setProperty("class", "btn-primary")
        self.btn_pair_connect.setFixedHeight(42)
        self.btn_pair_connect.setCursor(Qt.PointingHandCursor)
        self.btn_pair_connect.setStyleSheet("font-size: 13px; font-weight: 700; border-radius: 6px; padding: 0 20px;")
        self.btn_pair_connect.clicked.connect(self._execute_pairing)

        p_btn_row.addWidget(self.btn_pair_back)
        p_btn_row.addStretch()
        p_btn_row.addWidget(self.btn_pair_connect)
        p_layout.addLayout(p_btn_row)

        self.stack.addWidget(self.page_pair)

        card_layout.addWidget(self.stack)
        center_row.addWidget(self.card)
        center_row.addStretch()

        root_layout.addStretch()
        root_layout.addLayout(center_row)
        root_layout.addStretch()

    def _go_to_step_2(self):
        self._auto_detect_pairing_file()
        self.stack.setCurrentIndex(1)
        self.txt_code.setFocus()

    def _auto_detect_pairing_file(self):
        # Scan common paths: Current directory, Downloads, Desktop
        candidates = [
            Path.cwd(),
            Path.cwd() / "laptop",
            Path.home() / "Downloads",
            Path.home() / "Desktop"
        ]
        # Priority 1: Exact turnkey file NexWake_Pairing.remotepc
        for d in candidates:
            if d.exists():
                exact = d / "NexWake_Pairing.remotepc"
                if exact.is_file():
                    self.txt_pairing_path.setText(str(exact))
                    return

        # Priority 2: Newest *.remotepc file by modification time
        found_files = []
        for d in candidates:
            if d.exists():
                try:
                    for f in d.glob("*.remotepc"):
                        if f.is_file():
                            found_files.append(f)
                except Exception:
                    pass
        if found_files:
            found_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            self.txt_pairing_path.setText(str(found_files[0]))

    def _browse_pairing_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select NexWake Pairing Profile (.remotepc)",
            str(Path.home() / "Downloads"),
            "NexWake Pairing Profiles (*.remotepc);;All Files (*)"
        )
        if file_path:
            self.txt_pairing_path.setText(file_path)

    def _execute_pairing(self):
        file_path_str = self.txt_pairing_path.text().strip()
        code = self.txt_code.text().strip()

        if not file_path_str or not Path(file_path_str).exists():
            QMessageBox.warning(self, "Profile Required", "Please select a valid .remotepc pairing file.")
            return

        if not code:
            QMessageBox.warning(self, "Code Required", "Please enter the 8-character pairing code.")
            return

        target_path = Path(file_path_str)
        self.lbl_status.setText("Decrypting profile and storing credentials...")
        self.lbl_status.setStyleSheet("color: #2563EB;")

        ok, msg = self.config_store.import_pairing_file(target_path, code)
        if ok:
            QMessageBox.information(self, "Pairing Complete", "Successfully paired with host PC!")
            self.setup_completed.emit()
        else:
            self.lbl_status.setText(f"✗ {msg}")
            self.lbl_status.setStyleSheet("color: #EF4444;")
            QMessageBox.critical(
                self,
                "Pairing Failed",
                f"What happened:\n{msg}\n\nWhat to do next:\n"
                "Verify the 8-character code displayed on your PC screen and check that the pairing file has not expired."
            )

    def _handle_import_kit(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select NexWake_LaptopKit Folder",
            str(Path.home() / "Downloads")
        )
        if not folder:
            return

        kit_dir = Path(folder)
        ok, msg = self.config_store.import_laptop_kit(kit_dir)
        if ok:
            QMessageBox.information(self, "Setup Complete", msg)
            self.setup_completed.emit()
        else:
            QMessageBox.warning(self, "Import Failed", f"Could not import kit:\n{msg}")

    def update_theme(self, theme: ThemeColors):
        self.theme = theme
        self.lbl_welcome_title.setStyleSheet(f"font-size: 24px; font-weight: 800; color: {theme.text_primary};")
        self.lbl_welcome_desc.setStyleSheet(f"font-size: 13px; color: {theme.text_secondary}; line-height: 1.4;")
        self.lbl_pair_title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.text_primary};")
        self.lbl_pair_desc.setStyleSheet(f"font-size: 12px; color: {theme.text_secondary};")
        if hasattr(self, "lbl_file"):
            self.lbl_file.setStyleSheet(f"font-weight: 600; font-size: 12px; color: {theme.text_primary};")
        if hasattr(self, "lbl_code"):
            self.lbl_code.setStyleSheet(f"font-weight: 600; font-size: 12px; color: {theme.text_primary};")
        self.lbl_welcome_icon.setPixmap(get_svg_pixmap("zap", color=theme.accent, size=48))
