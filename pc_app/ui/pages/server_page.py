"""
NexWake: Server Connection Configuration Page (pc_app/ui/pages/server_page.py)
Supports two broker paths:
1. HiveMQ Cloud (Free, Recommended for Beginners)
2. Self-Hosted VPS (Paramiko 1-click SSH auto-setup or manual Mosquitto)
"""

import os
import json
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QLineEdit, QSpinBox, QComboBox, QFileDialog, QMessageBox,
    QButtonGroup, QRadioButton, QDialog, QPlainTextEdit, QProgressBar
)
from PySide6.QtCore import Qt, QThread, Signal

from pc_app.core.server_tester import ServerConnectionTester
from pc_app.core.vps_setup import execute_vps_mosquitto_setup, VpsSetupError
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon

WORKSPACE_DIR = Path(__file__).resolve().parent.parent.parent.parent


class VpsSetupThread(QThread):
    progress_signal = Signal(str)
    finished_signal = Signal(bool, str, dict)

    def __init__(self, host, port, username, password, key_file, script_path, ca_dest_path):
        super().__init__()
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.key_file = key_file
        self.script_path = script_path
        self.ca_dest_path = ca_dest_path

    def run(self):
        try:
            creds = execute_vps_mosquitto_setup(
                host=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                key_filename=self.key_file,
                script_path=self.script_path,
                ca_dest_path=self.ca_dest_path,
                log_callback=lambda msg: self.progress_signal.emit(msg)
            )
            self.finished_signal.emit(True, "Setup completed successfully!", creds)
        except Exception as e:
            self.finished_signal.emit(False, str(e), {})


class VpsSetupDialog(QDialog):
    """1-Click Automated VPS Setup Dialog using Paramiko SSH."""
    def __init__(self, theme: ThemeColors, ca_dest: Path, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.ca_dest = ca_dest
        self.result_creds = None
        self.worker_thread = None

        self.setWindowTitle("Automated VPS Mosquitto Setup (SSH)")
        self.setFixedSize(540, 530)
        self.setModal(True)

        self._init_ui()

    def _browse_key(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "Select SSH Private Key",
            str(Path.home() / ".ssh"),
            "All Files (*);;Key Files (*.pem *.id* id_*)"
        )
        if fpath:
            self.txt_key.setText(fpath)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Detect existing ~/.ssh keys or config
        default_key = ""
        default_user = "root"
        ssh_config_file = Path.home() / ".ssh" / "config"
        if ssh_config_file.exists():
            try:
                import paramiko
                cfg = paramiko.SSHConfig()
                with open(ssh_config_file, "r", encoding="utf-8") as f:
                    cfg.parse(f)
                for h in cfg.get_hostnames():
                    if h != "*":
                        hc = cfg.lookup(h)
                        if hc and hc.get("identityfile"):
                            cand = Path(os.path.expanduser(hc["identityfile"][0]))
                            if cand.exists():
                                default_key = str(cand)
                                default_user = hc.get("user", "root")
                                break
            except Exception:
                pass

        if not default_key:
            id_server = Path.home() / ".ssh" / "id_server"
            if id_server.exists():
                default_key = str(id_server)
                default_user = "dev"

        lbl_title = QLabel("1-Click Remote VPS Broker Auto-Setup", self)
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            "NexWake connects to your clean Linux VPS (Ubuntu/Debian) via SSH, installs "
            "Mosquitto, configures TLS & topic ACLs, and pulls credentials automatically. "
            "Your SSH password is never saved to disk.",
            self
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #6B7280; font-size: 12px;")
        layout.addWidget(lbl_desc)

        # Host & Port
        hp_row = QHBoxLayout()
        vbox_host = QVBoxLayout()
        lbl_host = QLabel("VPS Public IP or Hostname:", self)
        lbl_host.setStyleSheet("font-weight: 600;")
        self.txt_host = QLineEdit(self)
        self.txt_host.setPlaceholderText("e.g. 192.0.2.1 or vps.example.com")
        vbox_host.addWidget(lbl_host)
        vbox_host.addWidget(self.txt_host)

        vbox_port = QVBoxLayout()
        lbl_port = QLabel("SSH Port:", self)
        lbl_port.setStyleSheet("font-weight: 600;")
        self.spin_port = QSpinBox(self)
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(22)
        vbox_port.addWidget(lbl_port)
        vbox_port.addWidget(self.spin_port)

        hp_row.addLayout(vbox_host, stretch=1)
        hp_row.addLayout(vbox_port)
        layout.addLayout(hp_row)

        # User & Password
        up_row = QHBoxLayout()
        vbox_user = QVBoxLayout()
        lbl_user = QLabel("SSH Username:", self)
        lbl_user.setStyleSheet("font-weight: 600;")
        self.txt_user = QLineEdit(default_user, self)
        vbox_user.addWidget(lbl_user)
        vbox_user.addWidget(self.txt_user)

        vbox_pass = QVBoxLayout()
        lbl_pass = QLabel("SSH / Sudo Password:", self)
        lbl_pass.setStyleSheet("font-weight: 600;")
        self.txt_pass = QLineEdit(self)
        self.txt_pass.setEchoMode(QLineEdit.Password)
        self.txt_pass.setPlaceholderText("Password for user/sudo")
        vbox_pass.addWidget(lbl_pass)
        vbox_pass.addWidget(self.txt_pass)

        up_row.addLayout(vbox_user)
        up_row.addLayout(vbox_pass)
        layout.addLayout(up_row)

        # SSH Private Key row
        key_box = QVBoxLayout()
        lbl_key = QLabel("SSH Private Key (auto-detected if empty):", self)
        lbl_key.setStyleSheet("font-weight: 600;")
        key_row = QHBoxLayout()
        self.txt_key = QLineEdit(default_key, self)
        self.txt_key.setPlaceholderText("e.g. C:/Users/.../.ssh/id_server (Optional)")
        btn_browse_key = QPushButton("Browse...", self)
        btn_browse_key.clicked.connect(self._browse_key)
        key_row.addWidget(self.txt_key, stretch=1)
        key_row.addWidget(btn_browse_key)
        key_box.addWidget(lbl_key)
        key_box.addLayout(key_row)
        layout.addLayout(key_box)

        # Progress / Output
        self.txt_log = QPlainTextEdit(self)
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet("background-color: #111827; color: #10B981; font-family: monospace; font-size: 11px;")
        layout.addWidget(self.txt_log)

        # Buttons
        btn_row = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_start = QPushButton("Start Auto-Setup", self)
        self.btn_start.setProperty("class", "btn-primary")
        self.btn_start.clicked.connect(self._start_setup)

        btn_row.addStretch()
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_start)
        layout.addLayout(btn_row)

    def _start_setup(self):
        host = self.txt_host.text().strip()
        port = self.spin_port.value()
        user = self.txt_user.text().strip()
        pwd = self.txt_pass.text()
        key_file = self.txt_key.text().strip() or None

        if not host:
            QMessageBox.warning(self, "Input Required", "Please enter your VPS IP address.")
            return

        if not pwd and not key_file:
            QMessageBox.warning(self, "Input Required", "Please enter the SSH password or select an SSH Private Key.")
            return

        self.btn_start.setEnabled(False)
        self.txt_log.clear()
        self.txt_log.appendPlainText(f"[*] Starting auto-setup on {host}...")

        script_path = WORKSPACE_DIR / "server" / "setup_mosquitto.sh"

        self.worker_thread = VpsSetupThread(
            host=host,
            port=port,
            username=user,
            password=pwd,
            key_file=key_file,
            script_path=script_path,
            ca_dest_path=self.ca_dest
        )
        self.worker_thread.progress_signal.connect(self._on_progress)
        self.worker_thread.finished_signal.connect(self._on_finished)
        self.worker_thread.start()

    def _on_progress(self, msg: str):
        self.txt_log.appendPlainText(msg)

    def _on_finished(self, success: bool, msg: str, creds: dict):
        self.btn_start.setEnabled(True)
        if success:
            self.result_creds = creds
            self.txt_log.appendPlainText("\n[✓] Done! Credentials pulled and root CA saved.")
            QMessageBox.information(self, "Setup Succeeded", "Mosquitto successfully configured on your VPS!")
            self.accept()
        else:
            self.txt_log.appendPlainText(f"\n[!] Error: {msg}")
            QMessageBox.critical(self, "Setup Failed", f"VPS Auto-Setup failed:\n{msg}")


class ServerConnectionPage(QWidget):
    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme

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

        self._init_ui()
        self._load_credentials()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title
        header_title = QLabel("MQTT Cloud Broker Connection", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        main_layout.addWidget(header_title)

        # Mode Selection Row
        mode_card = QFrame(self)
        mode_card.setObjectName("ModeCard")
        mode_layout = QVBoxLayout(mode_card)
        mode_layout.setContentsMargins(16, 12, 16, 12)

        lbl_mode = QLabel("Choose Broker Type:", mode_card)
        lbl_mode.setStyleSheet("font-weight: 600;")
        mode_layout.addWidget(lbl_mode)

        btn_row = QHBoxLayout()
        self.rb_hivemq = QRadioButton("HiveMQ Cloud Free (Recommended for Beginners)", mode_card)
        self.rb_selfhosted = QRadioButton("Self-Hosted VPS (Mosquitto)", mode_card)
        self.rb_hivemq.setChecked(True)

        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.rb_hivemq)
        self.mode_group.addButton(self.rb_selfhosted)
        self.rb_hivemq.toggled.connect(self._on_mode_changed)

        btn_row.addWidget(self.rb_hivemq)
        btn_row.addWidget(self.rb_selfhosted)
        btn_row.addStretch()
        mode_layout.addLayout(btn_row)
        main_layout.addWidget(mode_card)

        # HiveMQ Cloud Card
        self.hivemq_card = QFrame(self)
        self.hivemq_card.setObjectName("HiveMQCard")
        hive_layout = QVBoxLayout(self.hivemq_card)
        hive_layout.setContentsMargins(16, 16, 16, 16)
        hive_layout.setSpacing(12)

        lbl_hive_guide = QLabel(
            "<b>Quick 3-Step Setup:</b><br>"
            "1. Sign up free at <a href='https://www.hivemq.com/cloud/' style='color:#3B82F6;'>hivemq.com/cloud</a> (no credit card required, 2 minutes)<br>"
            "2. Create a free cluster &rarr; copy your <b>Cluster URL</b><br>"
            "3. Add Credentials (under <i>Access Management &rarr; Users</i>) &rarr; enter username & password below",
            self.hivemq_card
        )
        lbl_hive_guide.setOpenExternalLinks(True)
        lbl_hive_guide.setWordWrap(True)
        hive_layout.addWidget(lbl_hive_guide)

        # HiveMQ Fields
        h_row1 = QHBoxLayout()
        v_hurl = QVBoxLayout()
        lbl_hurl = QLabel("HiveMQ Cluster URL:", self.hivemq_card)
        lbl_hurl.setStyleSheet("font-weight: 600;")
        self.txt_hive_url = QLineEdit(self.hivemq_card)
        self.txt_hive_url.setPlaceholderText("e.g. xxxxxxxx.s1.eu.hivemq.cloud")
        v_hurl.addWidget(lbl_hurl)
        v_hurl.addWidget(self.txt_hive_url)

        v_hport = QVBoxLayout()
        lbl_hport = QLabel("TLS Port:", self.hivemq_card)
        lbl_hport.setStyleSheet("font-weight: 600;")
        self.txt_hive_port = QLineEdit("8883", self.hivemq_card)
        self.txt_hive_port.setEnabled(False)
        self.txt_hive_port.setFixedWidth(80)
        v_hport.addWidget(lbl_hport)
        v_hport.addWidget(self.txt_hive_port)

        h_row1.addLayout(v_hurl, stretch=1)
        h_row1.addLayout(v_hport)
        hive_layout.addLayout(h_row1)

        h_row2 = QHBoxLayout()
        v_huser = QVBoxLayout()
        lbl_huser = QLabel("HiveMQ Username:", self.hivemq_card)
        lbl_huser.setStyleSheet("font-weight: 600;")
        self.txt_hive_user = QLineEdit(self.hivemq_card)
        self.txt_hive_user.setPlaceholderText("Username created in HiveMQ Users tab")
        v_huser.addWidget(lbl_huser)
        v_huser.addWidget(self.txt_hive_user)

        v_hpass = QVBoxLayout()
        lbl_hpass = QLabel("HiveMQ Password (Hidden):", self.hivemq_card)
        lbl_hpass.setStyleSheet("font-weight: 600;")
        self.txt_hive_pass = QLineEdit(self.hivemq_card)
        self.txt_hive_pass.setEchoMode(QLineEdit.Password)
        v_hpass.addWidget(lbl_hpass)
        v_hpass.addWidget(self.txt_hive_pass)

        h_row2.addLayout(v_huser)
        h_row2.addLayout(v_hpass)
        hive_layout.addLayout(h_row2)

        lbl_hive_note = QLabel("✓ HiveMQ uses standard public CA certificates — no CA file upload required.", self.hivemq_card)
        lbl_hive_note.setStyleSheet("color: #10B981; font-size: 11px;")
        hive_layout.addWidget(lbl_hive_note)

        main_layout.addWidget(self.hivemq_card)

        # Self-Hosted VPS Card
        self.selfhosted_card = QFrame(self)
        self.selfhosted_card.setObjectName("SelfHostedCard")
        self_layout = QVBoxLayout(self.selfhosted_card)
        self_layout.setContentsMargins(16, 16, 16, 16)
        self_layout.setSpacing(12)

        top_sh_row = QHBoxLayout()
        lbl_sh_info = QLabel("<b>Self-Hosted Mosquitto Broker</b> on VPS or Linux server:", self.selfhosted_card)
        self.btn_auto_vps = QPushButton("1-Click Auto-Setup VPS (SSH)...", self.selfhosted_card)
        self.btn_auto_vps.setProperty("class", "btn-primary")
        self.btn_auto_vps.clicked.connect(self._open_vps_setup)

        top_sh_row.addWidget(lbl_sh_info)
        top_sh_row.addStretch()
        top_sh_row.addWidget(self.btn_auto_vps)
        self_layout.addLayout(top_sh_row)

        hp_layout = QHBoxLayout()
        host_box = QVBoxLayout()
        lbl_host = QLabel("Broker Host IP or Domain:", self.selfhosted_card)
        lbl_host.setStyleSheet("font-weight: 600;")
        self.txt_host = QLineEdit(self.selfhosted_card)
        self.txt_host.setPlaceholderText("e.g. your-vps-ip or broker.example.com")
        host_box.addWidget(lbl_host)
        host_box.addWidget(self.txt_host)

        port_box = QVBoxLayout()
        lbl_port = QLabel("TLS Port:", self.selfhosted_card)
        lbl_port.setStyleSheet("font-weight: 600;")
        self.spin_port = QSpinBox(self.selfhosted_card)
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(8883)
        self.spin_port.setFixedWidth(100)
        port_box.addWidget(lbl_port)
        port_box.addWidget(self.spin_port)

        hp_layout.addLayout(host_box, stretch=1)
        hp_layout.addLayout(port_box)
        self_layout.addLayout(hp_layout)

        tls_box = QVBoxLayout()
        lbl_tls = QLabel("TLS Certificate Mode:", self.selfhosted_card)
        lbl_tls.setStyleSheet("font-weight: 600;")
        self.combo_tls = QComboBox(self.selfhosted_card)
        self.combo_tls.addItems(["ca (Custom Self-Signed CA Certificate)", "system (System / Public CA)"])
        tls_box.addWidget(lbl_tls)
        tls_box.addWidget(self.combo_tls)
        self_layout.addLayout(tls_box)

        ca_box = QVBoxLayout()
        lbl_ca = QLabel("Root CA Certificate Path (ca.crt):", self.selfhosted_card)
        lbl_ca.setStyleSheet("font-weight: 600;")
        ca_row = QHBoxLayout()
        self.txt_ca = QLineEdit(self.selfhosted_card)
        self.btn_browse_ca = QPushButton("Browse...", self.selfhosted_card)
        self.btn_browse_ca.clicked.connect(self._browse_ca)
        ca_row.addWidget(self.txt_ca)
        ca_row.addWidget(self.btn_browse_ca)
        ca_box.addWidget(lbl_ca)
        ca_box.addLayout(ca_row)
        self_layout.addLayout(ca_box)

        creds_row = QHBoxLayout()
        user_box = QVBoxLayout()
        lbl_user = QLabel("PC Agent Username:", self.selfhosted_card)
        lbl_user.setStyleSheet("font-weight: 600;")
        self.txt_user = QLineEdit("pcagent", self.selfhosted_card)
        user_box.addWidget(lbl_user)
        user_box.addWidget(self.txt_user)

        pass_box = QVBoxLayout()
        lbl_pass = QLabel("pcagent Password (Hidden):", self.selfhosted_card)
        lbl_pass.setStyleSheet("font-weight: 600;")
        self.txt_pass = QLineEdit(self.selfhosted_card)
        self.txt_pass.setEchoMode(QLineEdit.Password)
        pass_box.addWidget(lbl_pass)
        pass_box.addWidget(self.txt_pass)

        creds_row.addLayout(user_box)
        creds_row.addLayout(pass_box)
        self_layout.addLayout(creds_row)

        main_layout.addWidget(self.selfhosted_card)

        # Action Buttons
        btn_layout = QHBoxLayout()
        self.btn_test = QPushButton("Test Connection", self)
        self.btn_test.setProperty("class", "btn-primary")
        self.btn_test.setIcon(get_svg_icon("zap", color=self.theme.accent_text, size=16))
        self.btn_test.clicked.connect(self._test_connection)

        self.btn_save = QPushButton("Save Broker Settings", self)
        self.btn_save.setIcon(get_svg_icon("check_circle", color=self.theme.text_primary, size=16))
        self.btn_save.clicked.connect(self._save_credentials)

        btn_layout.addWidget(self.btn_test)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addStretch()
        main_layout.addLayout(btn_layout)

        main_layout.addStretch()
        self._on_mode_changed()

    def _on_mode_changed(self):
        is_hivemq = self.rb_hivemq.isChecked()
        self.hivemq_card.setVisible(is_hivemq)
        self.selfhosted_card.setVisible(not is_hivemq)

    def _open_vps_setup(self):
        dlg = VpsSetupDialog(self.theme, self.ca_file, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_creds:
            creds = dlg.result_creds
            self.txt_host.setText(creds.get("host", ""))
            self.spin_port.setValue(creds.get("port", 8883))
            self.combo_tls.setCurrentIndex(0)
            self.txt_ca.setText(str(self.ca_file))

            users = creds.get("users", {})
            pcagent = users.get("pcagent", {})
            self.txt_user.setText(pcagent.get("username", "pcagent"))
            self.txt_pass.setText(pcagent.get("password", ""))

            # Save automatically
            self._save_credentials_dict(creds, mode="selfhosted")

    def _load_credentials(self):
        if self.secrets_file.exists():
            try:
                with open(self.secrets_file, "r", encoding="utf-8") as f:
                    data = json.load(f)

                mode = data.get("broker_mode", "selfhosted" if data.get("tls_mode") == "ca" else "hivemq")
                if mode == "hivemq":
                    self.rb_hivemq.setChecked(True)
                    self.txt_hive_url.setText(data.get("host", ""))
                    users = data.get("users", {})
                    pcagent = users.get("pcagent", {})
                    self.txt_hive_user.setText(pcagent.get("username", ""))
                    self.txt_hive_pass.setText(pcagent.get("password", ""))
                else:
                    self.rb_selfhosted.setChecked(True)
                    self.txt_host.setText(data.get("host", ""))
                    self.spin_port.setValue(data.get("port", 8883))
                    self.combo_tls.setCurrentIndex(1 if data.get("tls_mode") == "system" else 0)
                    users = data.get("users", {})
                    pcagent = users.get("pcagent", {})
                    self.txt_user.setText(pcagent.get("username", "pcagent"))
                    self.txt_pass.setText(pcagent.get("password", ""))
            except Exception:
                pass

        if self.ca_file.exists():
            self.txt_ca.setText(str(self.ca_file))
        self._on_mode_changed()

    def _browse_ca(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Root CA Certificate",
            str(WORKSPACE_DIR),
            "Certificate Files (*.crt *.pem *.cer);;All Files (*)"
        )
        if path:
            self.txt_ca.setText(path)

    def _test_connection(self):
        is_hivemq = self.rb_hivemq.isChecked()
        if is_hivemq:
            host = self.txt_hive_url.text().strip()
            port = 8883
            tls_mode = "system"
            ca_path = None
            username = self.txt_hive_user.text().strip()
            password = self.txt_hive_pass.text().strip()
        else:
            host = self.txt_host.text().strip()
            port = self.spin_port.value()
            tls_mode = "system" if self.combo_tls.currentIndex() == 1 else "ca"
            ca_path = self.txt_ca.text().strip()
            username = self.txt_user.text().strip()
            password = self.txt_pass.text().strip()

        ok, msg = ServerConnectionTester.test_connection(
            host=host,
            port=port,
            tls_mode=tls_mode,
            ca_path=ca_path,
            username=username,
            password=password,
            timeout=6.0
        )

        if ok:
            QMessageBox.information(self, "Connection Test", msg)
        else:
            QMessageBox.warning(self, "Connection Test Failed", msg)

    def _save_credentials_dict(self, data: dict, mode: str):
        data["broker_mode"] = mode
        try:
            self.secrets_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.secrets_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            # Also attempt to mirror to ProgramData if writable
            prog_file = Path("C:/ProgramData/NexWake/secrets/broker_credentials.json")
            try:
                prog_file.parent.mkdir(parents=True, exist_ok=True)
                with open(prog_file, "w", encoding="utf-8") as pf:
                    json.dump(data, pf, indent=2)
            except Exception:
                pass
        except Exception as e:
            raise RuntimeError(f"Could not write credentials file: {e}")

    def _save_credentials(self):
        is_hivemq = self.rb_hivemq.isChecked()
        try:
            data = {}
            if self.secrets_file.exists():
                with open(self.secrets_file, "r", encoding="utf-8") as f:
                    data = json.load(f)

            if is_hivemq:
                host = self.txt_hive_url.text().strip()
                if not host:
                    QMessageBox.warning(self, "Missing Host", "HiveMQ Cluster URL cannot be empty.")
                    return
                data["broker_mode"] = "hivemq"
                data["host"] = host
                data["port"] = 8883
                data["tls_mode"] = "system"
                data.setdefault("users", {})
                data["users"]["pcagent"] = {
                    "username": self.txt_hive_user.text().strip(),
                    "password": self.txt_hive_pass.text().strip()
                }
                data["users"]["laptop"] = {
                    "username": self.txt_hive_user.text().strip(),
                    "password": self.txt_hive_pass.text().strip()
                }
                data["users"]["esp32"] = {
                    "username": self.txt_hive_user.text().strip(),
                    "password": self.txt_hive_pass.text().strip()
                }
            else:
                host = self.txt_host.text().strip()
                if not host:
                    QMessageBox.warning(self, "Missing Host", "Broker host cannot be empty.")
                    return
                data["broker_mode"] = "selfhosted"
                data["host"] = host
                data["port"] = self.spin_port.value()
                data["tls_mode"] = "system" if self.combo_tls.currentIndex() == 1 else "ca"
                data.setdefault("users", {})
                data["users"]["pcagent"] = {
                    "username": self.txt_user.text().strip(),
                    "password": self.txt_pass.text().strip()
                }

            self._save_credentials_dict(data, mode="hivemq" if is_hivemq else "selfhosted")
            QMessageBox.information(self, "Settings Saved", "Broker connection settings updated successfully.")
        except Exception as e:
            QMessageBox.critical(self, "Save Error", f"Could not save settings: {e}")

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_test.setIcon(get_svg_icon("refresh", color=theme.text_primary, size=14))
        self.btn_save.setIcon(get_svg_icon("check_circle", color=theme.accent_text, size=16))
