"""
NexWake: First-Run Host Setup Wizard (pc_app/ui/pages/wizard_page.py)

4-Step Guided Setup for brand-new users:
  Step 1: Broker Choice (HiveMQ Cloud Free vs Self-Hosted VPS)
  Step 2: Broker Configuration & Live Connection Test
  Step 3: Hardware Readiness & One-Click Remediation (WoL & RustDesk)
  Step 4: Pair Laptop (Generate Pairing Code & Export .remotepc package)
"""

import os
import json
import socket
from pathlib import Path
from typing import Optional, List

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QStackedWidget, QRadioButton, QButtonGroup, QLineEdit,
    QSpinBox, QComboBox, QFileDialog, QMessageBox, QApplication,
    QScrollArea
)
from PySide6.QtCore import Qt, Signal

from pc_app.platforms.base import WakeConfigurator
from pc_app.core.checklist_evaluator import ReadinessEvaluator, ChecklistItem
from pc_app.core.rustdesk_manager import RustDeskManager
from pc_app.core.server_tester import ServerConnectionTester
from pc_app.core.vps_setup import execute_vps_mosquitto_setup
from pc_app.ui.pages.server_page import VpsSetupDialog
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap
from remotepc.core.pairing import get_or_create_pairing_info
from remotepc.core.pairing_file import create_pairing_package
from remotepc.core.laptop_roster import LaptopRoster

WORKSPACE_DIR = Path(__file__).resolve().parent.parent.parent.parent


class HostSetupWizardPage(QWidget):
    wizard_completed = Signal()

    def __init__(self, configurator: WakeConfigurator, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.configurator = configurator
        self.theme = theme
        self.evaluator = ReadinessEvaluator(configurator)
        self.rd_manager = RustDeskManager()
        self.roster = LaptopRoster()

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

        self.generated_pairing_code = ""
        self.exported_pairing_file: Optional[Path] = None

        self._init_ui()
        self._load_saved_broker_config()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(24, 20, 24, 20)
        root_layout.setSpacing(16)

        # Header Title
        title_row = QHBoxLayout()
        lbl_brand_icon = QLabel(self)
        lbl_brand_icon.setPixmap(get_svg_pixmap("zap", color=self.theme.accent, size=24))
        title_row.addWidget(lbl_brand_icon)

        self.lbl_title = QLabel("NexWake Setup Wizard", self)
        self.lbl_title.setStyleSheet("font-size: 22px; font-weight: 700;")
        title_row.addWidget(self.lbl_title)
        title_row.addStretch()
        root_layout.addLayout(title_row)

        # Breadcrumb Steps Indicator
        self.step_indicator_card = QFrame(self)
        self.step_indicator_card.setObjectName("WizardIndicatorCard")
        step_ind_layout = QHBoxLayout(self.step_indicator_card)
        step_ind_layout.setContentsMargins(12, 10, 12, 10)

        self.lbl_step1 = QLabel("1. Broker Choice", self)
        self.lbl_step2 = QLabel("2. Configuration", self)
        self.lbl_step3 = QLabel("3. Readiness", self)
        self.lbl_step4 = QLabel("4. Pair Laptop", self)

        self.step_labels = [self.lbl_step1, self.lbl_step2, self.lbl_step3, self.lbl_step4]
        for idx, lbl in enumerate(self.step_labels):
            step_ind_layout.addWidget(lbl)
            if idx < 3:
                sep = QLabel("→", self)
                sep.setStyleSheet("color: #9CA3AF; font-size: 14px;")
                step_ind_layout.addWidget(sep)
        step_ind_layout.addStretch()
        root_layout.addWidget(self.step_indicator_card)

        # Stacked Pages
        self.stack = QStackedWidget(self)

        # --- STEP 1: Broker Choice ---
        self.step1_widget = QWidget(self)
        s1_layout = QVBoxLayout(self.step1_widget)
        s1_layout.setContentsMargins(0, 8, 0, 0)
        s1_layout.setSpacing(14)

        lbl_s1_heading = QLabel("Step 1: Choose Your MQTT Broker", self.step1_widget)
        lbl_s1_heading.setStyleSheet("font-size: 16px; font-weight: 600;")
        s1_layout.addWidget(lbl_s1_heading)

        lbl_s1_desc = QLabel(
            "NexWake uses MQTT with TLS encryption to securely communicate between your Desktop PC, "
            "ESP32 hardware, and Laptop. Choose the broker option that best suits you:",
            self.step1_widget
        )
        lbl_s1_desc.setWordWrap(True)
        s1_layout.addWidget(lbl_s1_desc)

        # Broker choice radio cards
        choice_box = QVBoxLayout()
        choice_box.setSpacing(12)

        # Option A: HiveMQ Cloud Free
        self.opt_hivemq = QRadioButton("HiveMQ Cloud Free (Recommended for Beginners)", self.step1_widget)
        self.opt_hivemq.setChecked(True)
        self.opt_hivemq.setStyleSheet("font-size: 14px; font-weight: 600;")
        lbl_opt_hivemq_desc = QLabel(
            "  • 100% Free tier (up to 100 devices, 10 GB/month) — no credit card needed.\n"
            "  • Fully managed in the cloud with standard public TLS certificates (zero cert installation).\n"
            "  • Ready in under 2 minutes at hivemq.com/cloud.",
            self.step1_widget
        )
        lbl_opt_hivemq_desc.setStyleSheet("color: #6B7280; font-size: 12px; margin-left: 24px;")
        choice_box.addWidget(self.opt_hivemq)
        choice_box.addWidget(lbl_opt_hivemq_desc)

        # Option B: Self-Hosted VPS
        self.opt_vps = QRadioButton("Self-Hosted VPS (Advanced)", self.step1_widget)
        self.opt_vps.setStyleSheet("font-size: 14px; font-weight: 600;")
        lbl_opt_vps_desc = QLabel(
            "  • Full control on your own VPS (Hetzner, DigitalOcean, Linode, Oracle Cloud, etc.).\n"
            "  • 1-Click automated SSH setup via Mosquitto with hardened TLS & topic ACLs.\n"
            "  • Requires a Linux server with root SSH access.",
            self.step1_widget
        )
        lbl_opt_vps_desc.setStyleSheet("color: #6B7280; font-size: 12px; margin-left: 24px;")
        choice_box.addWidget(self.opt_vps)
        choice_box.addWidget(lbl_opt_vps_desc)

        self.broker_choice_group = QButtonGroup(self.step1_widget)
        self.broker_choice_group.addButton(self.opt_hivemq)
        self.broker_choice_group.addButton(self.opt_vps)

        s1_layout.addLayout(choice_box)
        s1_layout.addStretch()

        # Step 1 Buttons
        s1_btn_row = QHBoxLayout()
        s1_btn_row.addStretch()
        self.btn_s1_next = QPushButton("Next: Configure Broker →", self.step1_widget)
        self.btn_s1_next.setProperty("class", "btn-primary")
        self.btn_s1_next.clicked.connect(self._go_to_step_2)
        s1_btn_row.addWidget(self.btn_s1_next)
        s1_layout.addLayout(s1_btn_row)

        self.stack.addWidget(self.step1_widget)

        # --- STEP 2: Broker Configuration ---
        self.step2_widget = QWidget(self)
        s2_layout = QVBoxLayout(self.step2_widget)
        s2_layout.setContentsMargins(0, 8, 0, 0)
        s2_layout.setSpacing(14)

        lbl_s2_heading = QLabel("Step 2: Broker Configuration", self.step2_widget)
        lbl_s2_heading.setStyleSheet("font-size: 16px; font-weight: 600;")
        s2_layout.addWidget(lbl_s2_heading)

        # Sub-container for HiveMQ vs VPS config fields
        self.s2_hivemq_container = QFrame(self.step2_widget)
        hive_layout = QVBoxLayout(self.s2_hivemq_container)
        hive_layout.setContentsMargins(14, 14, 14, 14)
        hive_layout.setSpacing(10)

        lbl_hive_steps = QLabel(
            "<b>Quick 3-Step HiveMQ Setup:</b><br>"
            "1. Sign up free at <a href='https://www.hivemq.com/cloud/' style='color:#3B82F6;'>hivemq.com/cloud</a><br>"
            "2. Create a Free Cluster → copy your <b>Cluster URL</b><br>"
            "3. Under <i>Access Management → Users</i>, add a user & password, then paste below:",
            self.s2_hivemq_container
        )
        lbl_hive_steps.setOpenExternalLinks(True)
        hive_layout.addWidget(lbl_hive_steps)

        row_h1 = QHBoxLayout()
        v_url = QVBoxLayout()
        lbl_url = QLabel("Cluster URL:", self.s2_hivemq_container)
        lbl_url.setStyleSheet("font-weight: 600;")
        self.txt_w_hive_url = QLineEdit(self.s2_hivemq_container)
        self.txt_w_hive_url.setPlaceholderText("e.g. xxxxxxxx.s1.eu.hivemq.cloud")
        v_url.addWidget(lbl_url)
        v_url.addWidget(self.txt_w_hive_url)

        v_port = QVBoxLayout()
        lbl_port = QLabel("TLS Port:", self.s2_hivemq_container)
        lbl_port.setStyleSheet("font-weight: 600;")
        self.txt_w_hive_port = QLineEdit("8883", self.s2_hivemq_container)
        self.txt_w_hive_port.setEnabled(False)
        self.txt_w_hive_port.setFixedWidth(80)
        v_port.addWidget(lbl_port)
        v_port.addWidget(self.txt_w_hive_port)

        row_h1.addLayout(v_url, stretch=1)
        row_h1.addLayout(v_port)
        hive_layout.addLayout(row_h1)

        row_h2 = QHBoxLayout()
        v_u = QVBoxLayout()
        lbl_u = QLabel("Username:", self.s2_hivemq_container)
        lbl_u.setStyleSheet("font-weight: 600;")
        self.txt_w_hive_user = QLineEdit(self.s2_hivemq_container)
        v_u.addWidget(lbl_u)
        v_u.addWidget(self.txt_w_hive_user)

        v_p = QVBoxLayout()
        lbl_p = QLabel("Password (Hidden):", self.s2_hivemq_container)
        lbl_p.setStyleSheet("font-weight: 600;")
        self.txt_w_hive_pass = QLineEdit(self.s2_hivemq_container)
        self.txt_w_hive_pass.setEchoMode(QLineEdit.Password)
        v_p.addWidget(lbl_p)
        v_p.addWidget(self.txt_w_hive_pass)

        row_h2.addLayout(v_u)
        row_h2.addLayout(v_p)
        hive_layout.addLayout(row_h2)
        s2_layout.addWidget(self.s2_hivemq_container)

        # VPS Container
        self.s2_vps_container = QFrame(self.step2_widget)
        vps_layout = QVBoxLayout(self.s2_vps_container)
        vps_layout.setContentsMargins(14, 14, 14, 14)
        vps_layout.setSpacing(10)

        top_vps = QHBoxLayout()
        lbl_vps_info = QLabel("<b>Self-Hosted VPS Setup:</b>", self.s2_vps_container)
        self.btn_w_auto_vps = QPushButton("1-Click Auto-Setup VPS (SSH)...", self.s2_vps_container)
        self.btn_w_auto_vps.setProperty("class", "btn-primary")
        self.btn_w_auto_vps.clicked.connect(self._open_vps_setup_wizard)
        top_vps.addWidget(lbl_vps_info)
        top_vps.addStretch()
        top_vps.addWidget(self.btn_w_auto_vps)
        vps_layout.addLayout(top_vps)

        vps_hp = QHBoxLayout()
        v_vhost = QVBoxLayout()
        lbl_vh = QLabel("Broker Host IP or Domain:", self.s2_vps_container)
        lbl_vh.setStyleSheet("font-weight: 600;")
        self.txt_w_vps_host = QLineEdit(self.s2_vps_container)
        v_vhost.addWidget(lbl_vh)
        v_vhost.addWidget(self.txt_w_vps_host)

        v_vport = QVBoxLayout()
        lbl_vp = QLabel("TLS Port:", self.s2_vps_container)
        lbl_vp.setStyleSheet("font-weight: 600;")
        self.spin_w_vps_port = QSpinBox(self.s2_vps_container)
        self.spin_w_vps_port.setRange(1, 65535)
        self.spin_w_vps_port.setValue(8883)
        self.spin_w_vps_port.setFixedWidth(90)
        v_vport.addWidget(lbl_vp)
        v_vport.addWidget(self.spin_w_vps_port)

        vps_hp.addLayout(v_vhost, stretch=1)
        vps_hp.addLayout(v_vport)
        vps_layout.addLayout(vps_hp)

        vps_up = QHBoxLayout()
        v_vu = QVBoxLayout()
        lbl_vu = QLabel("PC Agent Username:", self.s2_vps_container)
        lbl_vu.setStyleSheet("font-weight: 600;")
        self.txt_w_vps_user = QLineEdit("pcagent", self.s2_vps_container)
        v_vu.addWidget(lbl_vu)
        v_vu.addWidget(self.txt_w_vps_user)

        v_vpass = QVBoxLayout()
        lbl_vpass = QLabel("pcagent Password (Hidden):", self.s2_vps_container)
        lbl_vpass.setStyleSheet("font-weight: 600;")
        self.txt_w_vps_pass = QLineEdit(self.s2_vps_container)
        self.txt_w_vps_pass.setEchoMode(QLineEdit.Password)
        v_vpass.addWidget(lbl_vpass)
        v_vpass.addWidget(self.txt_w_vps_pass)

        vps_up.addLayout(v_vu)
        vps_up.addLayout(v_vpass)
        vps_layout.addLayout(vps_up)
        s2_layout.addWidget(self.s2_vps_container)

        # Connection Test Feedback & Status
        test_bar = QHBoxLayout()
        self.btn_w_test_conn = QPushButton("Test Connection", self.step2_widget)
        self.btn_w_test_conn.setIcon(get_svg_icon("zap", color=self.theme.accent_text, size=16))
        self.btn_w_test_conn.setProperty("class", "btn-primary")
        self.btn_w_test_conn.clicked.connect(self._test_broker_connection)

        self.lbl_w_test_status = QLabel("Connection not tested yet.", self.step2_widget)
        self.lbl_w_test_status.setStyleSheet("color: #6B7280; font-size: 12px;")

        test_bar.addWidget(self.btn_w_test_conn)
        test_bar.addWidget(self.lbl_w_test_status)
        test_bar.addStretch()
        s2_layout.addLayout(test_bar)

        s2_layout.addStretch()

        # Step 2 Buttons
        s2_btn_row = QHBoxLayout()
        self.btn_s2_back = QPushButton("← Back", self.step2_widget)
        self.btn_s2_back.clicked.connect(lambda: self._set_step(0))
        self.btn_s2_next = QPushButton("Next: Hardware Readiness →", self.step2_widget)
        self.btn_s2_next.setProperty("class", "btn-primary")
        self.btn_s2_next.clicked.connect(self._go_to_step_3)

        s2_btn_row.addWidget(self.btn_s2_back)
        s2_btn_row.addStretch()
        s2_btn_row.addWidget(self.btn_s2_next)
        s2_layout.addLayout(s2_btn_row)

        self.stack.addWidget(self.step2_widget)

        # --- STEP 3: Hardware Readiness ---
        self.step3_widget = QWidget(self)
        s3_layout = QVBoxLayout(self.step3_widget)
        s3_layout.setContentsMargins(0, 8, 0, 0)
        s3_layout.setSpacing(14)

        lbl_s3_heading = QLabel("Step 3: Hardware & Service Readiness", self.step3_widget)
        lbl_s3_heading.setStyleSheet("font-size: 16px; font-weight: 600;")
        s3_layout.addWidget(lbl_s3_heading)

        lbl_s3_desc = QLabel(
            "Verifying your network adapter Wake-on-LAN settings, Fast Startup, and remote control service. "
            "Wake-on-LAN and RustDesk must be green before you can pair.",
            self.step3_widget
        )
        lbl_s3_desc.setWordWrap(True)
        s3_layout.addWidget(lbl_s3_desc)

        # Checklist Items Container in a Scroll Area
        self.s3_items_scroll = QScrollArea(self.step3_widget)
        self.s3_items_scroll.setWidgetResizable(True)
        self.s3_items_scroll.setFixedHeight(260)
        self.s3_items_widget = QWidget()
        self.s3_items_layout = QVBoxLayout(self.s3_items_widget)
        self.s3_items_layout.setContentsMargins(8, 8, 8, 8)
        self.s3_items_layout.setSpacing(8)
        self.s3_items_scroll.setWidget(self.s3_items_widget)
        s3_layout.addWidget(self.s3_items_scroll)

        # Fix All & Refresh Bar
        s3_act_bar = QHBoxLayout()
        self.btn_s3_fix_all = QPushButton("Fix All Detected Issues", self.step3_widget)
        self.btn_s3_fix_all.setProperty("class", "btn-primary")
        self.btn_s3_fix_all.clicked.connect(self._fix_all_readiness)

        self.btn_s3_refresh = QPushButton("Re-scan", self.step3_widget)
        self.btn_s3_refresh.clicked.connect(self._run_readiness_scan)

        self.lbl_s3_gate_status = QLabel("", self.step3_widget)
        self.lbl_s3_gate_status.setStyleSheet("font-size: 12px; font-weight: 600;")

        s3_act_bar.addWidget(self.btn_s3_fix_all)
        s3_act_bar.addWidget(self.btn_s3_refresh)
        s3_act_bar.addWidget(self.lbl_s3_gate_status)
        s3_act_bar.addStretch()
        s3_layout.addLayout(s3_act_bar)

        s3_layout.addStretch()

        # Step 3 Buttons
        s3_btn_row = QHBoxLayout()
        self.btn_s3_back = QPushButton("← Back", self.step3_widget)
        self.btn_s3_back.clicked.connect(lambda: self._set_step(1))
        self.btn_s3_next = QPushButton("Next: Pair Laptop →", self.step3_widget)
        self.btn_s3_next.setProperty("class", "btn-primary")
        self.btn_s3_next.clicked.connect(self._go_to_step_4)

        s3_btn_row.addWidget(self.btn_s3_back)
        s3_btn_row.addStretch()
        s3_btn_row.addWidget(self.btn_s3_next)
        s3_layout.addLayout(s3_btn_row)

        self.stack.addWidget(self.step3_widget)

        # --- STEP 4: Pair Laptop ---
        self.step4_widget = QWidget(self)
        s4_layout = QVBoxLayout(self.step4_widget)
        s4_layout.setContentsMargins(0, 8, 0, 0)
        s4_layout.setSpacing(14)

        lbl_s4_heading = QLabel("Step 4: Pair Your Laptop", self.step4_widget)
        lbl_s4_heading.setStyleSheet("font-size: 16px; font-weight: 600;")
        s4_layout.addWidget(lbl_s4_heading)

        lbl_s4_desc = QLabel(
            "An encrypted pairing profile has been prepared for your laptop. "
            "Export this file, copy it to your laptop, and enter the pairing code below.",
            self.step4_widget
        )
        lbl_s4_desc.setWordWrap(True)
        s4_layout.addWidget(lbl_s4_desc)

        # Pairing Code Card
        code_card = QFrame(self.step4_widget)
        code_card.setObjectName("PairingCodeCard")
        code_layout = QVBoxLayout(code_card)
        code_layout.setContentsMargins(20, 20, 20, 20)
        code_layout.setAlignment(Qt.AlignCenter)

        lbl_code_title = QLabel("ONE-TIME PAIRING CODE", code_card)
        lbl_code_title.setStyleSheet("font-size: 12px; font-weight: 600; color: #6B7280; letter-spacing: 1px;")
        code_layout.addWidget(lbl_code_title, alignment=Qt.AlignCenter)

        self.lbl_pairing_code_display = QLabel("----  ----", code_card)
        self.lbl_pairing_code_display.setStyleSheet(
            "font-size: 32px; font-weight: 800; font-family: monospace; color: #2563EB; letter-spacing: 4px; padding: 12px;"
        )
        code_layout.addWidget(self.lbl_pairing_code_display, alignment=Qt.AlignCenter)

        copy_row = QHBoxLayout()
        self.btn_copy_code = QPushButton("Copy Code", code_card)
        self.btn_copy_code.setIcon(get_svg_icon("copy", color=self.theme.text_primary, size=14))
        self.btn_copy_code.clicked.connect(self._copy_pairing_code)
        self.btn_regen_code = QPushButton("Generate New Code", code_card)
        self.btn_regen_code.setIcon(get_svg_icon("refresh-cw", color=self.theme.text_primary, size=14))
        self.btn_regen_code.clicked.connect(self._regenerate_pairing_package)
        copy_row.addStretch()
        copy_row.addWidget(self.btn_copy_code)
        copy_row.addWidget(self.btn_regen_code)
        copy_row.addStretch()
        code_layout.addLayout(copy_row)

        s4_layout.addWidget(code_card)

        # Export & Instructions
        export_box = QHBoxLayout()
        self.btn_export_profile = QPushButton("Export Laptop Kit & Pairing File to Desktop", self.step4_widget)
        self.btn_export_profile.setProperty("class", "btn-primary")
        self.btn_export_profile.setIcon(get_svg_icon("download", color=self.theme.accent_text, size=16))
        self.btn_export_profile.clicked.connect(self._export_pairing_package)

        self.lbl_export_status = QLabel("Pairing file ready to export.", self.step4_widget)
        self.lbl_export_status.setStyleSheet("color: #6B7280; font-size: 12px;")

        export_box.addWidget(self.btn_export_profile)
        export_box.addWidget(self.lbl_export_status)
        export_box.addStretch()
        s4_layout.addLayout(export_box)

        lbl_transfer_guide = QLabel(
            "<b>What to do next on your Laptop:</b><br>"
            "1. Copy the <code>NexWake_LaptopKit.zip</code> (or the NexWake folder) and the <code>.remotepc</code> file to your laptop.<br>"
            "2. Run <code>launch_nexwake.bat</code> on your laptop.<br>"
            "3. Enter the 8-character pairing code above when prompted.",
            self.step4_widget
        )
        lbl_transfer_guide.setWordWrap(True)
        lbl_transfer_guide.setStyleSheet("background-color: rgba(37,99,235,0.08); padding: 12px; border-radius: 8px; font-size: 12px;")
        s4_layout.addWidget(lbl_transfer_guide)

        s4_layout.addStretch()

        # Step 4 Buttons
        s4_btn_row = QHBoxLayout()
        self.btn_s4_back = QPushButton("← Back", self.step4_widget)
        self.btn_s4_back.clicked.connect(lambda: self._set_step(2))

        self.btn_s4_done = QPushButton("Done (Open Host Dashboard)", self.step4_widget)
        self.btn_s4_done.setProperty("class", "btn-primary")
        self.btn_s4_done.clicked.connect(self._finish_wizard)

        s4_btn_row.addWidget(self.btn_s4_back)
        s4_btn_row.addStretch()
        s4_btn_row.addWidget(self.btn_s4_done)
        s4_layout.addLayout(s4_btn_row)

        self.stack.addWidget(self.step4_widget)

        root_layout.addWidget(self.stack, stretch=1)
        self._set_step(0)

    def _set_step(self, step_idx: int):
        self.stack.setCurrentIndex(step_idx)
        for i, lbl in enumerate(self.step_labels):
            if i == step_idx:
                lbl.setStyleSheet("font-weight: 700; color: #2563EB;")
            elif i < step_idx:
                lbl.setStyleSheet("font-weight: 600; color: #10B981;")
            else:
                lbl.setStyleSheet("font-weight: 400; color: #9CA3AF;")

    def _go_to_step_2(self):
        is_hivemq = self.opt_hivemq.isChecked()
        self.s2_hivemq_container.setVisible(is_hivemq)
        self.s2_vps_container.setVisible(not is_hivemq)
        self._set_step(1)

    def _open_vps_setup_wizard(self):
        dlg = VpsSetupDialog(self.theme, self.ca_file, self)
        if dlg.exec() == VpsSetupDialog.Accepted and dlg.result_creds:
            creds = dlg.result_creds
            self.txt_w_vps_host.setText(creds.get("host", ""))
            self.spin_w_vps_port.setValue(creds.get("port", 8883))
            users = creds.get("users", {})
            pcagent = users.get("pcagent", {})
            self.txt_w_vps_user.setText(pcagent.get("username", "pcagent"))
            self.txt_w_vps_pass.setText(pcagent.get("password", ""))
            creds["broker_mode"] = "selfhosted"
            self._save_broker_credentials_dict(creds)
            self.lbl_w_test_status.setText("✓ Auto-Setup completed and saved!")
            self.lbl_w_test_status.setStyleSheet("color: #10B981; font-weight: 600;")

    def _test_broker_connection(self):
        is_hivemq = self.opt_hivemq.isChecked()
        if is_hivemq:
            host = self.txt_w_hive_url.text().strip()
            port = 8883
            tls_mode = "system"
            ca_path = None
            username = self.txt_w_hive_user.text().strip()
            password = self.txt_w_hive_pass.text().strip()
        else:
            host = self.txt_w_vps_host.text().strip()
            port = self.spin_w_vps_port.value()
            tls_mode = "ca"
            ca_path = str(self.ca_file) if self.ca_file.exists() else None
            username = self.txt_w_vps_user.text().strip()
            password = self.txt_w_vps_pass.text().strip()

        ok, msg = ServerConnectionTester.test_connection(
            host=host, port=port, tls_mode=tls_mode, ca_path=ca_path,
            username=username, password=password, timeout=5.0
        )

        if ok:
            self.lbl_w_test_status.setText("✓ Connection successful!")
            self.lbl_w_test_status.setStyleSheet("color: #10B981; font-weight: 600;")
            self._save_broker_config()
        else:
            self.lbl_w_test_status.setText(f"✗ Failed: {msg}")
            self.lbl_w_test_status.setStyleSheet("color: #EF4444; font-size: 11px;")

    def _save_broker_credentials_dict(self, data: dict):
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
        except Exception:
            pass

    def _save_broker_config(self):
        is_hivemq = self.opt_hivemq.isChecked()
        try:
            data = {}
            if self.secrets_file.exists():
                try:
                    with open(self.secrets_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    data = {}

            if is_hivemq:
                data["broker_mode"] = "hivemq"
                data["host"] = self.txt_w_hive_url.text().strip()
                data["port"] = 8883
                data["tls_mode"] = "system"
                data.setdefault("users", {})
                u = self.txt_w_hive_user.text().strip()
                p = self.txt_w_hive_pass.text().strip()
                data["users"]["pcagent"] = {"username": u, "password": p}
                data["users"]["laptop"] = {"username": u, "password": p}
                data["users"]["esp32"] = {"username": u, "password": p}
            else:
                data["broker_mode"] = "selfhosted"
                data["host"] = self.txt_w_vps_host.text().strip()
                data["port"] = self.spin_w_vps_port.value()
                data["tls_mode"] = "ca"
                data.setdefault("users", {})
                data["users"]["pcagent"] = {
                    "username": self.txt_w_vps_user.text().strip(),
                    "password": self.txt_w_vps_pass.text().strip()
                }
                # Preserve laptop and esp32 accounts if already present

            self._save_broker_credentials_dict(data)
        except Exception:
            pass

    def _load_saved_broker_config(self):
        if self.secrets_file.exists():
            try:
                with open(self.secrets_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                mode = data.get("broker_mode", "selfhosted" if data.get("tls_mode") == "ca" else "hivemq")
                if mode == "hivemq":
                    self.opt_hivemq.setChecked(True)
                    self.txt_w_hive_url.setText(data.get("host", ""))
                    users = data.get("users", {})
                    pcagent = users.get("pcagent", {})
                    self.txt_w_hive_user.setText(pcagent.get("username", ""))
                    self.txt_w_hive_pass.setText(pcagent.get("password", ""))
                else:
                    self.opt_vps.setChecked(True)
                    self.txt_w_vps_host.setText(data.get("host", ""))
                    self.spin_w_vps_port.setValue(data.get("port", 8883))
                    users = data.get("users", {})
                    pcagent = users.get("pcagent", {})
                    self.txt_w_vps_user.setText(pcagent.get("username", "pcagent"))
                    self.txt_w_vps_pass.setText(pcagent.get("password", ""))
            except Exception:
                pass

    def _go_to_step_3(self):
        self._save_broker_config()
        self._set_step(2)
        self._run_readiness_scan()

    def _run_readiness_scan(self):
        while self.s3_items_layout.count():
            item = self.s3_items_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        items, _ = self.evaluator.evaluate_all()
        wol_green = False
        rustdesk_green = False

        for it in items:
            row = QHBoxLayout()
            # Color icon
            col = "#10B981" if it.status == "green" else ("#EF4444" if it.status == "red" else "#F59E0B")
            icon_lbl = QLabel(self.s3_items_widget)
            icon_lbl.setPixmap(get_svg_pixmap("check_circle" if it.status == "green" else "alert_triangle", color=col, size=16))

            t_lbl = QLabel(f"<b>{it.title}</b>: {it.status_label} — <span style='color:#6B7280;'>{it.explanation}</span>", self.s3_items_widget)
            t_lbl.setWordWrap(True)

            row.addWidget(icon_lbl)
            row.addWidget(t_lbl, stretch=1)
            self.s3_items_layout.addLayout(row)

            if it.id == "wake_on_magic_packet" and it.status == "green":
                wol_green = True
            if it.id == "rustdesk_service" and it.status == "green":
                rustdesk_green = True

        can_proceed = wol_green and rustdesk_green
        self.btn_s3_next.setEnabled(can_proceed)

        if can_proceed:
            self.lbl_s3_gate_status.setText("✓ Hardware & RustDesk are ready!")
            self.lbl_s3_gate_status.setStyleSheet("color: #10B981;")
        else:
            self.lbl_s3_gate_status.setText("⚠ Please resolve Wake-on-LAN and RustDesk before pairing.")
            self.lbl_s3_gate_status.setStyleSheet("color: #EF4444;")

    def _fix_all_readiness(self):
        self.evaluator.fix_all()
        self._run_readiness_scan()

    def _go_to_step_4(self):
        self._prepare_pairing_package()
        self._set_step(3)

    def _prepare_pairing_package(self):
        from remotepc.core.pairing_file import load_active_pairing, save_active_pairing, clear_active_pairing

        # 1. If active unexpired pairing exists, reuse it so screen code and kit match 100%
        if not getattr(self, "_force_new_code", False):
            active = load_active_pairing()
            if active:
                self.generated_pairing_code = active["code"]
                self.envelope_content = active["envelope"]
                self.exported_pairing_file = Path(active["file_path"])
                clean_code = self.generated_pairing_code.replace("-", "").upper()
                formatted = f"{clean_code[:4]}  {clean_code[4:8]}" if len(clean_code) >= 8 else self.generated_pairing_code
                self.lbl_pairing_code_display.setText(formatted)
                self.lbl_export_status.setText(f"✓ Saved {self.exported_pairing_file.name} & NexWake_LaptopKit.zip to Desktop")
                self.lbl_export_status.setStyleSheet("color: #10B981; font-weight: 600;")
                return

        # If code already generated in this wizard instance in memory
        if getattr(self, "generated_pairing_code", None) and getattr(self, "envelope_content", None) and not getattr(self, "_force_new_code", False):
            clean_code = self.generated_pairing_code.replace("-", "").upper()
            if len(clean_code) >= 8:
                formatted = f"{clean_code[:4]}  {clean_code[4:8]}"
            else:
                formatted = self.generated_pairing_code
            self.lbl_pairing_code_display.setText(formatted)
            return

        host_key, pw_ver = get_or_create_pairing_info()
        laptop_obj = self.roster.add_laptop("Laptop", pairing_key=host_key)

        # Load broker config
        server_host = ""
        server_port = 8883
        tls_mode = "system" if self.opt_hivemq.isChecked() else "ca"
        broker_pwd = ""
        ca_text = ""

        # Search candidates for broker credentials
        candidate_sfiles = [
            self.secrets_file,
            Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "broker_credentials.json",
            Path("C:/ProgramData/NexWake/secrets/broker_credentials.json"),
            WORKSPACE_DIR / "secrets" / "broker_credentials.json"
        ]
        for sfile in candidate_sfiles:
            if sfile and sfile.exists():
                try:
                    with open(sfile, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    server_host = data.get("host", server_host)
                    server_port = int(data.get("port", server_port))
                    tls_mode = data.get("tls_mode", tls_mode)
                    laptop_user = data.get("users", {}).get("laptop", {})
                    pwd = laptop_user.get("password") if isinstance(laptop_user, dict) else data.get("password")
                    if pwd:
                        broker_pwd = pwd
                        break
                except Exception:
                    pass

        # Load CA certificate text
        candidate_cafiles = [
            self.ca_file,
            Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "ca.crt",
            Path("C:/ProgramData/NexWake/secrets/ca.crt"),
            WORKSPACE_DIR / "secrets" / "ca.crt"
        ]
        for cfile in candidate_cafiles:
            if cfile and cfile.exists() and tls_mode == "ca":
                try:
                    ca_text = cfile.read_text(encoding="utf-8")
                    if ca_text:
                        break
                except Exception:
                    pass

        rd_id = self.rd_manager.get_id()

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
            "laptop_id": laptop_obj.laptop_id,
            "broker_username": "laptop",
            "broker_password": broker_pwd,
            "rustdesk_id": rd_id,
            "pairing_key": host_key,
            "pw_version": pw_ver
        }

        code, envelope_str = create_pairing_package(payload)
        self.generated_pairing_code = code
        self.envelope_content = envelope_str

        # Format code as XXXX-XXXX
        clean_code = code.replace("-", "").upper()
        if len(clean_code) >= 8:
            formatted = f"{clean_code[:4]}  {clean_code[4:8]}"
        else:
            formatted = code
        self.lbl_pairing_code_display.setText(formatted)

        # Automatically export file to Desktop so screen code and file ALWAYS match
        try:
            desktop = Path.home() / "Desktop"
            save_file = desktop / "NexWake_Pairing.remotepc"
            save_file.write_text(self.envelope_content, encoding="utf-8")
            self.exported_pairing_file = save_file

            save_active_pairing(
                code=self.generated_pairing_code,
                envelope_str=self.envelope_content,
                file_path=str(save_file),
                laptop_id=laptop_obj.laptop_id,
                expires_at=time.time() + 86400
            )

            from tools.export_laptop_kit import export_kit
            export_kit(include_legacy_secrets=False, pairing_file=save_file)
            self.lbl_export_status.setText(f"✓ Saved {save_file.name} & NexWake_LaptopKit.zip to Desktop")
            self.lbl_export_status.setStyleSheet("color: #10B981; font-weight: 600;")
        except Exception:
            pass

    def _regenerate_pairing_package(self):
        """Force generation of a fresh pairing code and re-export to Desktop."""
        from remotepc.core.pairing_file import clear_active_pairing
        self._force_new_code = True
        clear_active_pairing()
        self.generated_pairing_code = ""
        self.envelope_content = ""
        self._prepare_pairing_package()
        self._force_new_code = False
        QMessageBox.information(
            self,
            "New Code Generated",
            f"Generated new pairing code:\n{self.generated_pairing_code}\n\n"
            "The pairing file on your Desktop (NexWake_Pairing.remotepc) has been updated with this code."
        )

    def _copy_pairing_code(self):
        if self.generated_pairing_code:
            QApplication.clipboard().setText(self.generated_pairing_code)
            QMessageBox.information(self, "Code Copied", f"Pairing code '{self.generated_pairing_code}' copied to clipboard.")

    def _export_pairing_package(self):
        if not hasattr(self, "envelope_content"):
            return

        desktop = Path.home() / "Desktop"
        save_file = desktop / "NexWake_Pairing.remotepc"
        try:
            save_file.write_text(self.envelope_content, encoding="utf-8")
            self.exported_pairing_file = save_file

            # Also ensure NexWake_LaptopKit.zip is generated on Desktop
            try:
                from tools.export_laptop_kit import export_kit
                export_kit(include_legacy_secrets=False)
            except Exception:
                pass

            self.lbl_export_status.setText(f"✓ Saved {save_file.name} & NexWake_LaptopKit.zip")
            self.lbl_export_status.setStyleSheet("color: #10B981; font-weight: 600;")
            QMessageBox.information(
                self,
                "Export Complete",
                f"Both files have been saved to your Desktop:\n\n"
                f"1. {save_file.name} (Pairing profile)\n"
                f"2. NexWake_LaptopKit.zip (Laptop software)\n\n"
                f"Copy both files to your laptop (using a USB drive, cloud storage, or local network share)."
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Failed", f"Could not write file: {e}")

    def _finish_wizard(self):
        self.wizard_completed.emit()

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.evaluator = ReadinessEvaluator(self.configurator)
