"""
Remote PC: Settings & Preferences Dialog (laptop/ui/settings_dialog.py)
Configures broker connection parameters, remote display preferences, resolution matching,
and provides a secret-sanitized log viewer.
"""

import os
import re
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
    QLabel, QLineEdit, QSpinBox, QCheckBox, QPushButton,
    QPlainTextEdit, QFileDialog, QMessageBox, QFormLayout, QComboBox
)
from PySide6.QtCore import Qt, Signal

from remotepc.core.config_store import ConfigStore
from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_icon

class SettingsDialog(QDialog):
    settings_saved = Signal()

    def __init__(self, config_store: ConfigStore, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.config_store = config_store
        self.theme = theme

        self.setWindowTitle("Remote PC: Settings")
        self.setMinimumSize(580, 500)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(14)

        self.tabs = QTabWidget(self)

        # Tab 1: Connection & Broker
        self.tab_broker = QWidget()
        broker_layout = QFormLayout(self.tab_broker)
        broker_layout.setContentsMargins(16, 16, 16, 16)
        broker_layout.setSpacing(12)

        self.txt_host = QLineEdit(self.tab_broker)
        self.txt_host.setText(self.config_store.config.broker_host)
        self.txt_host.setPlaceholderText("e.g. your-vps-ip or broker.example.com")

        self.spin_port = QSpinBox(self.tab_broker)
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(self.config_store.config.broker_port)

        # CA Cert Picker
        ca_row = QHBoxLayout()
        self.txt_ca = QLineEdit(self.tab_broker)
        self.txt_ca.setText(self.config_store.config.ca_cert_path)
        btn_ca = QPushButton("Browse...", self.tab_broker)
        btn_ca.setProperty("class", "btn-secondary")
        btn_ca.clicked.connect(self._browse_ca)
        ca_row.addWidget(self.txt_ca)
        ca_row.addWidget(btn_ca)

        # Broker Password (Keyring only)
        self.txt_pwd = QLineEdit(self.tab_broker)
        self.txt_pwd.setEchoMode(QLineEdit.Password)
        self.txt_pwd.setPlaceholderText("(Leave blank to keep existing password)")

        broker_layout.addRow("Broker Host IP / Domain:", self.txt_host)
        broker_layout.addRow("Port (TLS):", self.spin_port)
        broker_layout.addRow("CA Certificate Path:", ca_row)
        broker_layout.addRow("Broker Password (laptop):", self.txt_pwd)

        self.tabs.addTab(self.tab_broker, "Broker & TLS")

        # Tab 2: Remote Desktop & Display
        self.tab_general = QWidget()
        gen_layout = QFormLayout(self.tab_general)
        gen_layout.setContentsMargins(16, 16, 16, 16)
        gen_layout.setSpacing(12)

        self.txt_pc_name = QLineEdit(self.tab_general)
        self.txt_pc_name.setText(self.config_store.config.pc_display_name)

        self.txt_device_id = QLineEdit(self.tab_general)
        self.txt_device_id.setText(self.config_store.config.device_id)

        self.txt_pc_mac = QLineEdit(self.tab_general)
        self.txt_pc_mac.setText(getattr(self.config_store.config, "pc_mac", ""))
        self.txt_pc_mac.setPlaceholderText("e.g. AA-BB-CC-DD-EE-FF (Primary Ethernet MAC)")

        self.spin_timeout = QSpinBox(self.tab_general)
        self.spin_timeout.setRange(30, 600)
        self.spin_timeout.setValue(self.config_store.config.wake_timeout_seconds)
        self.spin_timeout.setSuffix(" seconds")

        # Display Strategy Dropdown (Tri-state)
        self.combo_display_mode = QComboBox(self.tab_general)
        self.combo_display_mode.addItems([
            "Match PC screen to laptop (default ON)",
            "Scale to fit (PC resolution untouched)",
            "Off (original 1:1 resolution)"
        ])
        cur_disp_mode = getattr(self.config_store.config, "display_mode", "match")
        if cur_disp_mode == "match":
            self.combo_display_mode.setCurrentIndex(0)
        elif cur_disp_mode == "scale":
            self.combo_display_mode.setCurrentIndex(1)
        elif cur_disp_mode == "off":
            self.combo_display_mode.setCurrentIndex(2)
        elif not self.config_store.config.scale_adaptive:
            self.combo_display_mode.setCurrentIndex(2)
        else:
            self.combo_display_mode.setCurrentIndex(0)

        lbl_display_info = QLabel("Match PC screen changes the PC screen to match your laptop while connected, with auto-restore on disconnect. Scale to fit leaves the PC untouched.", self.tab_general)
        lbl_display_info.setWordWrap(True)
        lbl_display_info.setStyleSheet("font-size: 11px; color: #888888;")

        gen_layout.addRow("PC Display Name:", self.txt_pc_name)
        gen_layout.addRow("Device ID:", self.txt_device_id)
        gen_layout.addRow("Host PC MAC (Local WoL):", self.txt_pc_mac)
        gen_layout.addRow("Wake Boot Timeout:", self.spin_timeout)
        gen_layout.addRow("Display Adaptation:", self.combo_display_mode)
        gen_layout.addRow("", lbl_display_info)

        # Password Auto-Sync Status & Re-sync Action
        sync_row = QHBoxLayout()
        self.lbl_pw_sync = QLabel(self._get_pw_sync_text(), self.tab_general)
        self.lbl_pw_sync.setStyleSheet("font-weight: 600;")
        btn_resync = QPushButton("Re-sync", self.tab_general)
        btn_resync.setProperty("class", "btn-secondary")
        btn_resync.clicked.connect(self._on_resync_clicked)
        btn_import_pairing = QPushButton("Import Pairing File...", self.tab_general)
        btn_import_pairing.setProperty("class", "btn-secondary")
        btn_import_pairing.clicked.connect(self._on_import_pairing_clicked)
        btn_import_kit = QPushButton("Import Kit Folder...", self.tab_general)
        btn_import_kit.setProperty("class", "btn-secondary")
        btn_import_kit.clicked.connect(self._on_import_kit_clicked)
        sync_row.addWidget(self.lbl_pw_sync)
        sync_row.addWidget(btn_resync)
        sync_row.addWidget(btn_import_pairing)
        sync_row.addWidget(btn_import_kit)
        sync_row.addStretch()
        gen_layout.addRow("RustDesk Password:", sync_row)

        self.tabs.addTab(self.tab_general, "Display & Timing")

        # Tab 3: Sanitized Log Viewer
        self.tab_logs = QWidget()
        logs_layout = QVBoxLayout(self.tab_logs)
        logs_layout.setContentsMargins(12, 12, 12, 12)
        logs_layout.setSpacing(8)

        lbl_log_note = QLabel("Recent application events (passwords and secrets are automatically sanitized):", self.tab_logs)
        lbl_log_note.setStyleSheet("font-size: 11px;")

        self.txt_logs = QPlainTextEdit(self.tab_logs)
        self.txt_logs.setReadOnly(True)
        self._load_sanitized_logs()

        btn_refresh_log = QPushButton("Refresh Logs", self.tab_logs)
        btn_refresh_log.setProperty("class", "btn-secondary")
        btn_refresh_log.clicked.connect(self._load_sanitized_logs)

        logs_layout.addWidget(lbl_log_note)
        logs_layout.addWidget(self.txt_logs)
        logs_layout.addWidget(btn_refresh_log, alignment=Qt.AlignRight)

        self.tabs.addTab(self.tab_logs, "Diagnostics & Logs")

        main_layout.addWidget(self.tabs)

        # Bottom Action Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.setProperty("class", "btn-secondary")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton("Save Settings", self)
        self.btn_save.setProperty("class", "btn-primary")
        self.btn_save.clicked.connect(self._save_settings)

        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)

        main_layout.addLayout(btn_row)

    def _browse_ca(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Root CA Certificate",
            str(Path.home()),
            "Certificate Files (*.crt *.pem *.cer);;All Files (*)"
        )
        if file_path:
            self.txt_ca.setText(file_path)

    def _save_settings(self):
        host = self.txt_host.text().strip()
        if not host:
            QMessageBox.warning(
                self,
                "Validation Error",
                "What happened:\nBroker host IP cannot be empty.\n\nWhat to do next:\nEnter the broker IP or domain name."
            )
            return

        self.config_store.config.broker_host = host
        self.config_store.config.broker_port = self.spin_port.value()
        self.config_store.config.ca_cert_path = self.txt_ca.text().strip()
        self.config_store.config.pc_display_name = self.txt_pc_name.text().strip() or "Host PC"
        self.config_store.config.device_id = self.txt_device_id.text().strip() or "default"
        self.config_store.config.pc_mac = self.txt_pc_mac.text().strip()
        self.config_store.config.wake_timeout_seconds = self.spin_timeout.value()
        
        mode_idx = self.combo_display_mode.currentIndex()
        if mode_idx == 0:
            self.config_store.config.display_mode = "match"
            self.config_store.config.scale_adaptive = True
        elif mode_idx == 1:
            self.config_store.config.display_mode = "scale"
            self.config_store.config.scale_adaptive = True
        else:
            self.config_store.config.display_mode = "off"
            self.config_store.config.scale_adaptive = False

        # Apply display adaptation immediately to RustDesk configs
        try:
            from remotepc.core.view_style import ensure_scale_adaptive, get_local_screen_resolution
            rd_id = self.config_store.config.last_rustdesk_id or ""
            target_res = get_local_screen_resolution() if mode_idx == 0 else None
            ensure_scale_adaptive(
                peer_id=rd_id,
                enable=self.config_store.config.scale_adaptive,
                force=True,
                target_resolution=target_res
            )
        except Exception:
            pass

        # Update broker password if new value entered
        new_pwd = self.txt_pwd.text().strip()
        if new_pwd:
            try:
                self.config_store.set_broker_password(new_pwd)
            except Exception as e:
                QMessageBox.critical(
                    self,
                    "Keyring Error",
                    f"What happened:\nCould not store password in OS credential store: {e}\n\nWhat to do next:\nEnsure Windows Credential Manager is accessible."
                )
                return

        self.config_store.save()
        self.settings_saved.emit()
        self.accept()

    def _load_sanitized_logs(self):
        """Read recent log lines and remove any sensitive tokens/passwords."""
        log_dir = self.config_store.config_dir / "logs"
        log_lines = []
        if log_dir.exists():
            for f in sorted(log_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:2]:
                try:
                    lines = f.read_text(encoding="utf-8", errors="ignore").splitlines()[-50:]
                    log_lines.extend(lines)
                except Exception:
                    pass

        if not log_lines:
            log_lines = [
                f"[INFO] Remote PC Dashboard v1.1.0 started",
                f"[INFO] Platform: {self.config_store.platform.name}",
                f"[INFO] Config directory: {self.config_store.config_dir}",
                f"[INFO] Broker target: {self.config_store.config.broker_host}:{self.config_store.config.broker_port}",
                f"[INFO] TLS Mode: {self.config_store.config.tls_mode}",
                f"[INFO] Auto Scale Adaptive: {self.config_store.config.scale_adaptive}"
            ]

        # Sanitization pass
        sanitized = []
        secret_pattern = re.compile(r'(password|secret|token|key|pairing_key)\s*[:=]\s*[^\s,]+', re.IGNORECASE)
        for line in log_lines:
            cleaned = secret_pattern.sub(r'\1: [REDACTED]', line)
            sanitized.append(cleaned)

        self.txt_logs.setPlainText("\n".join(sanitized))

    def _get_pw_sync_text(self) -> str:
        pairing_key = self.config_store.get_pairing_key()
        if not pairing_key:
            return "This laptop is not paired with the PC. Re-import the kit."
        v = self.config_store.config.pw_version
        if v == 0:
            self.config_store.sync_rustdesk_password(1)
            v = self.config_store.config.pw_version or 1
        return f"Password in sync (v{v})"

    def _on_resync_clicked(self):
        target_v = self.config_store.config.pw_version or 1
        parent = self.parent()
        if parent and hasattr(parent, "worker") and parent.worker and getattr(parent.worker, "_pc_heartbeat", None):
            hb = parent.worker._pc_heartbeat
            if hb.pw_version is not None:
                target_v = max(target_v, hb.pw_version)
        ok, msg = self.config_store.sync_rustdesk_password(target_v)
        if ok:
            QMessageBox.information(
                self,
                "Password Synchronized",
                f"Success:\n{msg}\n\nThe latest RustDesk password has been derived from your pairing key "
                f"and stored in your laptop's secure OS credential store."
            )
        else:
            QMessageBox.warning(
                self,
                "Password Sync Failed",
                f"Warning:\n{msg}\n\nWhat to do next:\nRe-import the laptop kit to refresh your pairing credentials."
            )
        self.lbl_pw_sync.setText(self._get_pw_sync_text())

    def _on_import_kit_clicked(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select RemotePC_LaptopKit Folder",
            str(Path.home() / "Downloads")
        )
        if not folder:
            return

        kit_dir = Path(folder)
        ok, msg = self.config_store.import_laptop_kit(kit_dir)
        if ok:
            QMessageBox.information(
                self,
                "Kit Imported",
                f"Success:\n{msg}\n\nYour laptop is now paired with the PC and password auto-sync is active."
            )
        else:
            QMessageBox.warning(self, "Import Failed", f"Error:\n{msg}")
        self.lbl_pw_sync.setText(self._get_pw_sync_text())

    def _on_import_pairing_clicked(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Remote PC Pairing File (.remotepc)",
            str(Path.home() / "Downloads"),
            "Remote PC Pairing Profiles (*.remotepc);;All Files (*)"
        )
        if not file_path:
            return

        from laptop.ui.setup_screen import PairingCodeInputDialog
        target_path = Path(file_path)
        dlg = PairingCodeInputDialog(target_path.name, self)
        if not dlg.exec():
            return

        code = dlg.get_code()
        if not code:
            QMessageBox.warning(self, "Code Required", "Pairing code cannot be empty.")
            return

        ok, msg = self.config_store.import_pairing_file(target_path, code)
        if ok:
            QMessageBox.information(self, "Pairing Complete", msg)
            self.lbl_pw_sync.setText(self._get_pw_sync_text())
            self.txt_host.setText(self.config_store.config.broker_host)
            self.spin_port.setValue(self.config_store.config.broker_port)
            self.txt_ca.setText(self.config_store.config.ca_cert_path)
        else:
            QMessageBox.critical(
                self,
                "Pairing Failed",
                f"What happened:\n{msg}\n\nWhat to do next:\n"
                "Verify the 8-character code displayed on your PC screen and check that the 10-minute validity window has not elapsed."
            )

