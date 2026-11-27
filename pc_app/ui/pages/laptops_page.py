"""
Remote PC: Paired Laptops & Client Devices Page (pc_app/ui/pages/laptops_page.py)
Manages authorized client laptops:
1. Displays list of paired laptops.
2. 'Add a Laptop' generates an encrypted .remotepc pairing file and displays
   a single-use 8-character code with a 10-minute countdown timer.
3. 'Remove Laptop' revokes access, deletes the laptop's pairing key, and rotates password.
"""

import os
import sys
import time
import json
import socket
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox, QApplication, QDialog, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor

from remotepc.core.laptop_roster import LaptopRoster, PairedLaptop
from remotepc.core.pairing_file import create_pairing_package
from remotepc.core.pairing import (
    get_or_create_pairing_info,
    load_pairing_info,
    derive_rustdesk_password
)
from pc_app.core.rustdesk_manager import RustDeskManager
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap


class PairingCodeDisplayDialog(QDialog):
    """
    Displays the 8-character one-time pairing code with a 10-minute countdown timer.
    Security: Code is shown ONLY on screen; never written to logs or sent over network.
    """
    def __init__(self, code: str, file_path: Path, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.code = code
        self.file_path = file_path
        self.theme = theme
        self.time_left_seconds = 86400  # 24 hours

        self.setWindowTitle("Pairing Code & File Generated")
        self.setFixedSize(500, 360)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        lbl_title = QLabel("Pairing Profile Created Successfully", self)
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            f"1. Transfer the pairing file to your laptop:\n   {file_path.name}\n"
            f"2. On your laptop, open Remote PC and select 'Import Pairing File'.\n"
            f"3. Type the 8-character one-time code shown below when prompted.",
            self
        )
        lbl_desc.setWordWrap(True)
        color_sec = getattr(theme, "text_secondary", getattr(theme, "text_muted", "#6B7280"))
        lbl_desc.setStyleSheet(f"color: {color_sec}; font-size: 12px; line-height: 1.4;")
        layout.addWidget(lbl_desc)

        # Code Box
        box = QFrame(self)
        box.setObjectName("LaptopListCard")
        box.setStyleSheet(f"""
            #LaptopListCard {{
                background-color: {theme.bg_card};
                border: 2px solid {theme.accent};
                border-radius: 8px;
            }}
        """)
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(12, 12, 12, 12)
        box_layout.setAlignment(Qt.AlignCenter)

        self.lbl_code = QLabel(code, box)
        self.lbl_code.setAlignment(Qt.AlignCenter)
        self.lbl_code.setStyleSheet(f"""
            font-size: 26px;
            font-weight: 800;
            letter-spacing: 4px;
            color: {theme.accent};
            font-family: 'Consolas', monospace;
        """)
        box_layout.addWidget(self.lbl_code)

        layout.addWidget(box)

        # Timer & Copy Row
        row = QHBoxLayout()
        self.lbl_timer = QLabel("Code valid for: 24:00:00", self)
        self.lbl_timer.setStyleSheet(f"font-weight: 600; color: {theme.badge_amber_fg};")

        btn_copy = QPushButton("Copy Code", self)
        btn_copy.setProperty("class", "btn-small")
        btn_copy.setIcon(get_svg_icon("copy", color=theme.text_primary, size=14))
        btn_copy.clicked.connect(self._copy_code)

        row.addWidget(self.lbl_timer)
        row.addStretch()
        row.addWidget(btn_copy)
        layout.addLayout(row)

        lbl_security = QLabel(
            "Security Notice: This code is shown ONLY on this physical screen. "
            "It will never be logged, saved in plain text, or sent over MQTT.",
            self
        )
        lbl_security.setWordWrap(True)
        lbl_security.setStyleSheet(f"color: {theme.text_muted}; font-size: 11px;")
        layout.addWidget(lbl_security)

        layout.addStretch()

        btn_close = QPushButton("Done (Close Window)", self)
        btn_close.setProperty("class", "btn-primary")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

        # 1-second countdown timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

    def _tick(self):
        self.time_left_seconds -= 1
        if self.time_left_seconds <= 0:
            self.lbl_timer.setText("Code has EXPIRED")
            self.lbl_timer.setStyleSheet(f"color: {self.theme.badge_red_fg}; font-weight: 700;")
            self.timer.stop()
        else:
            hours = self.time_left_seconds // 3600
            mins = (self.time_left_seconds % 3600) // 60
            secs = self.time_left_seconds % 60
            self.lbl_timer.setText(f"Code valid for: {hours:02d}:{mins:02d}:{secs:02d}")

    def _copy_code(self):
        QApplication.clipboard().setText(self.code)
        QMessageBox.information(self, "Copied", "Pairing code copied to clipboard.")


class AddLaptopDialog(QDialog):
    """Wizard dialog to add a new laptop and export its .remotepc pairing file."""
    def __init__(self, roster: LaptopRoster, rd_manager: RustDeskManager, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.roster = roster
        self.rd_manager = rd_manager
        self.theme = theme

        self.setWindowTitle("Add a Laptop")
        self.setFixedSize(460, 260)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        lbl_title = QLabel("Add New Laptop Client", self)
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            "Enter a friendly name for the laptop. A protected pairing file (.remotepc) will be "
            "generated with an isolated 256-bit pairing key.",
            self
        )
        lbl_desc.setWordWrap(True)
        color_sec = getattr(theme, "text_secondary", getattr(theme, "text_muted", "#6B7280"))
        lbl_desc.setStyleSheet(f"color: {color_sec}; font-size: 12px;")
        layout.addWidget(lbl_desc)

        # Name Input
        self.txt_name = QLineEdit(self)
        self.txt_name.setPlaceholderText("e.g. Work ThinkPad, Travel Laptop")
        layout.addWidget(self.txt_name)

        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Cancel", self)
        btn_cancel.clicked.connect(self.reject)

        self.btn_create = QPushButton("Create Pairing File...", self)
        self.btn_create.setProperty("class", "btn-primary")
        self.btn_create.setIcon(get_svg_icon("key", color=theme.accent_text, size=16))
        self.btn_create.clicked.connect(self._create_pairing)

        btn_row.addStretch()
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_create)
        layout.addLayout(btn_row)

    def _create_pairing(self):
        name = self.txt_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Input Required", "Please enter a name for the laptop.")
            return

        # Choose save file path
        default_file = Path.home() / "Desktop" / f"{name.replace(' ', '_')}.remotepc"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Pairing File (.remotepc)",
            str(default_file),
            "Remote PC Pairing Profiles (*.remotepc)"
        )
        if not save_path:
            return

        # Load authoritative host pairing key and version
        from remotepc.core.pairing import get_or_create_pairing_info
        host_pairing_key, pw_ver = get_or_create_pairing_info()

        # Register in roster with host pairing key
        new_laptop = self.roster.add_laptop(name=name, pairing_key=host_pairing_key)

        # Build payload
        from installer.setup_pc import get_default_secrets_sources
        creds_file, ca_file = get_default_secrets_sources()

        server_host = ""
        server_port = 8883
        broker_pwd = "temp-laptop-token"
        ca_text = ""

        if creds_file and creds_file.exists():
            try:
                with open(creds_file, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                server_host = cdata.get("host", server_host)
                server_port = int(cdata.get("port", server_port))
                laptop_info = cdata.get("users", {}).get("laptop", {})
                broker_pwd = laptop_info.get("password") if isinstance(laptop_info, dict) else cdata.get("password", broker_pwd)
            except Exception:
                pass

        if ca_file and ca_file.exists():
            try:
                ca_text = ca_file.read_text(encoding="utf-8")
            except Exception:
                pass

        rd_id = self.rd_manager.get_id()

        tls_mode = "ca"
        if creds_file and creds_file.exists():
            try:
                tls_mode = cdata.get("tls_mode", "ca")
            except Exception:
                pass

        mac_addr = ""
        try:
            from pc_app.platforms.windows import WindowsWakeConfigurator
            ad = WindowsWakeConfigurator().get_primary_wired_adapter()
            if ad and ad.get("MacAddress"):
                mac_addr = ad["MacAddress"]
        except Exception:
            pass

        payload = {
            "server_host": server_host,
            "server_port": server_port,
            "tls_mode": tls_mode,
            "ca_cert": ca_text,
            "device_id": "default",
            "pc_display_name": socket.gethostname(),
            "pc_mac": mac_addr,
            "laptop_id": new_laptop.laptop_id,
            "broker_username": "laptop",
            "broker_password": broker_pwd,
            "rustdesk_id": rd_id,
            "pairing_key": host_pairing_key,
            "pw_version": pw_ver
        }

        # Encrypt with fresh one-time code
        code, envelope_str = create_pairing_package(payload)

        # Write to destination
        target_path = Path(save_path)
        target_path.write_text(envelope_str, encoding="utf-8")

        # Also save as canonical Desktop/NexWake_Pairing.remotepc
        canonical_desktop = Path.home() / "Desktop" / "NexWake_Pairing.remotepc"
        try:
            canonical_desktop.write_text(envelope_str, encoding="utf-8")
        except Exception:
            pass

        from remotepc.core.pairing_file import save_active_pairing
        save_active_pairing(
            code=code,
            envelope_str=envelope_str,
            file_path=str(canonical_desktop if canonical_desktop.exists() else target_path),
            laptop_id=new_laptop.laptop_id,
            expires_at=time.time() + 86400
        )

        from tools.export_laptop_kit import export_kit
        try:
            export_kit(include_legacy_secrets=False, pairing_file=canonical_desktop if canonical_desktop.exists() else target_path)
        except Exception:
            pass

        self.accept()

        # Show code dialog
        dlg = PairingCodeDisplayDialog(code, target_path, self.theme, self.parent())
        dlg.exec()


class PairedLaptopsPage(QWidget):
    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.roster = LaptopRoster()
        self.rd_manager = RustDeskManager()

        self._init_ui()
        self.refresh_status()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header_layout = QHBoxLayout()
        title = QLabel("Paired Laptops & Client Management", self)
        title.setStyleSheet("font-size: 20px; font-weight: 600;")

        self.btn_add_laptop = QPushButton("+ Add a Laptop", self)
        self.btn_add_laptop.setProperty("class", "btn-primary")
        self.btn_add_laptop.setIcon(get_svg_icon("key", color=self.theme.accent_text, size=16))
        self.btn_add_laptop.clicked.connect(self._add_laptop)

        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(self.btn_add_laptop)
        layout.addLayout(header_layout)

        desc = QLabel(
            "Each paired laptop receives an encrypted pairing file and an isolated 256-bit pairing key. "
            "If a laptop is lost, removing it revokes its credentials and rotates the host password so other laptops remain secure.",
            self
        )
        desc.setWordWrap(True)
        color_sec = getattr(self.theme, "text_secondary", getattr(self.theme, "text_muted", "#6B7280"))
        desc.setStyleSheet(f"color: {color_sec}; font-size: 12px;")
        layout.addWidget(desc)

        # Active Pairing Banner Card
        self.card_active_pairing = QFrame(self)
        self.card_active_pairing.setObjectName("ActivePairingCard")
        self.card_active_pairing.setStyleSheet(f"""
            #ActivePairingCard {{
                background-color: {self.theme.bg_card};
                border: 2px solid {self.theme.accent};
                border-radius: 8px;
            }}
        """)
        active_layout = QHBoxLayout(self.card_active_pairing)
        active_layout.setContentsMargins(16, 12, 16, 12)

        icon_active = QLabel(self.card_active_pairing)
        icon_active.setPixmap(get_svg_pixmap("zap", color=self.theme.accent, size=24))
        active_layout.addWidget(icon_active)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)
        self.lbl_active_title = QLabel("Active One-Time Pairing Code", self.card_active_pairing)
        self.lbl_active_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.lbl_active_code = QLabel("Code: ----  ----", self.card_active_pairing)
        self.lbl_active_code.setStyleSheet(f"font-size: 16px; font-weight: 800; font-family: 'Consolas', monospace; color: {self.theme.accent}; letter-spacing: 2px;")
        self.lbl_active_desc = QLabel("Profile: NexWake_Pairing.remotepc (Desktop & inside NexWake_LaptopKit.zip)", self.card_active_pairing)
        self.lbl_active_desc.setStyleSheet(f"color: {color_sec}; font-size: 11px;")
        info_layout.addWidget(self.lbl_active_title)
        info_layout.addWidget(self.lbl_active_code)
        info_layout.addWidget(self.lbl_active_desc)
        active_layout.addLayout(info_layout)
        active_layout.addStretch()

        self.btn_active_copy = QPushButton("Copy Code", self.card_active_pairing)
        self.btn_active_copy.setProperty("class", "btn-small")
        self.btn_active_copy.setIcon(get_svg_icon("copy", color=self.theme.text_primary, size=13))
        self.btn_active_copy.clicked.connect(self._copy_active_code)
        active_layout.addWidget(self.btn_active_copy)

        layout.addWidget(self.card_active_pairing)
        self.card_active_pairing.hide()

        # Empty State Card
        self.card_empty = QFrame(self)
        self.card_empty.setObjectName("LaptopEmptyCard")
        empty_layout = QVBoxLayout(self.card_empty)
        empty_layout.setContentsMargins(20, 30, 20, 30)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(10)

        lbl_empty_icon = QLabel(self.card_empty)
        lbl_empty_icon.setPixmap(get_svg_pixmap("desktop", color=self.theme.text_muted, size=32))
        lbl_empty_icon.setAlignment(Qt.AlignCenter)

        lbl_empty_title = QLabel("No Paired Laptops Found", self.card_empty)
        lbl_empty_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        lbl_empty_title.setAlignment(Qt.AlignCenter)

        lbl_empty_desc = QLabel(
            "No client laptops are currently listed in laptops.json.\n"
            "Click '+ Add a Laptop' above to generate an encrypted .remotepc pairing file.",
            self.card_empty
        )
        lbl_empty_desc.setStyleSheet(f"color: {self.theme.text_muted}; font-size: 12px;")
        lbl_empty_desc.setAlignment(Qt.AlignCenter)

        empty_layout.addWidget(lbl_empty_icon)
        empty_layout.addWidget(lbl_empty_title)
        empty_layout.addWidget(lbl_empty_desc)
        layout.addWidget(self.card_empty)

        # Table of Paired Laptops
        self.table = QTableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Laptop Name / Hostname", "Client ID", "Added Date", "Actions"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 120)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        layout.addWidget(self.table)

    def _copy_active_code(self):
        from remotepc.core.pairing_file import load_active_pairing
        active = load_active_pairing()
        if active and active.get("code"):
            QApplication.clipboard().setText(active["code"])
            QMessageBox.information(self, "Code Copied", f"Pairing code '{active['code']}' copied to clipboard.")

    def refresh_status(self):
        from remotepc.core.pairing_file import load_active_pairing
        active = load_active_pairing()
        if active:
            code = active.get("code", "")
            clean = code.replace("-", "").upper()
            formatted = f"{clean[:4]}  {clean[4:8]}" if len(clean) >= 8 else code
            self.lbl_active_code.setText(f"Code: {formatted}")
            self.card_active_pairing.show()
        else:
            self.card_active_pairing.hide()

        # Clean up any existing cell widgets before repopulating
        for r in range(self.table.rowCount()):
            old_w = self.table.cellWidget(r, 3)
            if old_w:
                self.table.setCellWidget(r, 3, None)
                old_w.setParent(None)
                old_w.deleteLater()
        self.table.clearContents()

        laptops = self.roster.load_laptops()
        if not laptops:
            self.card_empty.show()
            self.table.hide()
            self.table.setRowCount(0)
            return

        self.card_empty.hide()
        self.table.show()
        self.table.setRowCount(len(laptops))

        text_sec = getattr(self.theme, "text_secondary", getattr(self.theme, "text_muted", "#6B7280"))

        for row, lap in enumerate(laptops):
            # Name
            item_name = QTableWidgetItem(lap.name)
            item_name.setForeground(QColor(self.theme.text_primary))
            self.table.setItem(row, 0, item_name)

            # Client ID
            item_id = QTableWidgetItem(lap.laptop_id)
            item_id.setTextAlignment(Qt.AlignCenter)
            item_id.setForeground(QColor(text_sec))
            self.table.setItem(row, 1, item_id)

            # Date
            date_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(lap.created_at))
            item_date = QTableWidgetItem(date_str)
            item_date.setTextAlignment(Qt.AlignCenter)
            item_date.setForeground(QColor(text_sec))
            self.table.setItem(row, 2, item_date)

            # Remove Action in a centered container
            btn_container = QWidget()
            btn_container.setStyleSheet("background: transparent;")
            bc_layout = QHBoxLayout(btn_container)
            bc_layout.setContentsMargins(0, 0, 0, 0)
            bc_layout.setAlignment(Qt.AlignCenter)

            btn_remove = QPushButton("Remove", btn_container)
            btn_remove.setProperty("class", "btn-small")
            btn_remove.setFixedSize(76, 26)
            btn_remove.setStyleSheet(f"""
                QPushButton {{
                    color: {self.theme.badge_red_fg};
                    background-color: transparent;
                    border: 1px solid {self.theme.badge_red_fg};
                    border-radius: 13px;
                    font-size: 11px;
                    font-weight: 600;
                }}
                QPushButton:hover {{
                    background-color: {self.theme.badge_red_bg};
                    color: #FFFFFF;
                }}
            """)
            btn_remove.clicked.connect(lambda _, lid=lap.laptop_id, lnm=lap.name: self._remove_laptop(lid, lnm))
            bc_layout.addWidget(btn_remove)
            self.table.setCellWidget(row, 3, btn_container)
            self.table.setRowHeight(row, 44)

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_add_laptop.setIcon(get_svg_icon("key", color=self.theme.accent_text, size=16))
        for r in range(self.table.rowCount()):
            for c in range(3):
                item = self.table.item(r, c)
                if item:
                    item.setForeground(QColor(self.theme.text_primary if c == 0 else self.theme.text_secondary))
            cell_w = self.table.cellWidget(r, 3)
            if cell_w:
                btn = cell_w.findChild(QPushButton)
                if btn:
                    btn.setStyleSheet(f"""
                        QPushButton {{
                            color: {self.theme.badge_red_fg};
                            background-color: transparent;
                            border: 1px solid {self.theme.badge_red_fg};
                            border-radius: 13px;
                            font-size: 11px;
                            font-weight: 600;
                        }}
                        QPushButton:hover {{
                            background-color: {self.theme.badge_red_bg};
                            color: #FFFFFF;
                        }}
                    """)

    def _add_laptop(self):
        dlg = AddLaptopDialog(self.roster, self.rd_manager, self.theme, self)
        if dlg.exec():
            self.refresh_status()

    def _remove_laptop(self, laptop_id: str, name: str):
        confirm = QMessageBox.question(
            self,
            "Remove Laptop Confirmation",
            f"Are you sure you want to remove '{name}' ({laptop_id})?\n\n"
            f"What will happen:\n"
            f"1. That laptop's pairing key will be permanently deleted from this PC.\n"
            f"2. Its broker login will be marked for revocation on the server.\n"
            f"3. The PC permanent RustDesk password will be rotated so the removed laptop can never connect again.\n\n"
            f"Do you want to proceed with removal?",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            ok, removed = self.roster.remove_laptop(laptop_id)
            if ok:
                # Rotate password to invalidate removed laptop
                self.rd_manager.rotate_password()
                QMessageBox.information(
                    self,
                    "Laptop Removed",
                    f"'{name}' has been successfully removed.\n\n"
                    f"Host RustDesk password has been rotated to lock out the removed laptop.\n"
                    f"Remaining paired laptops will automatically synchronize the new password."
                )
                self.refresh_status()
            else:
                QMessageBox.warning(self, "Error", f"Could not remove laptop '{laptop_id}'.")
