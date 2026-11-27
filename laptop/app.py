"""
Remote PC: PySide6 Laptop Dashboard Window (laptop/app.py)
Unified under the Remote PC Design System:
- 220px fixed-width sidebar navigation with brand header and theme toggle
- Prominent PC Status Card with 18px bold hostname, large status pill, 3-column stats row,
  and 40px full-width dynamic Connect / Wake PC action button
- Clean 3-option Segmented Control for Screen Adaptation (Match screen / Scale to fit / Original 1:1)
- Context-aware Tier 1 Idle Warning Banner with Keep On action
- Collapsible activity and connection log viewer (collapsed by default)
- 24px margins, 16px card spacing, 10px radius, strictly conforming to design tokens.
"""

import os
import sys
import time
import json
import hashlib
import argparse
from typing import Optional
from pathlib import Path

# Ensure project root and kit root are in sys.path regardless of launch cwd
_PARENT_DIR = Path(__file__).resolve().parent.parent
if str(_PARENT_DIR) not in sys.path:
    sys.path.insert(0, str(_PARENT_DIR))
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGridLayout, QLabel, QStackedWidget, QMessageBox, QFrame, QScrollArea,
    QComboBox, QPushButton, QListWidget, QListWidgetItem, QPlainTextEdit
)
from PySide6.QtCore import Qt, QThread, Slot, QSize, Signal
from PySide6.QtGui import QFont, QIcon

from remotepc.core.models import (
    DeviceState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult, ESPState
)
from remotepc.core.config_store import ConfigStore
from remotepc.core.design_system import (
    FONT_FAMILY, FONT_MONO, CARD_RADIUS, SIDEBAR_WIDTH
)
from remotepc.version import __version__
from laptop.ui.theme import get_theme, generate_stylesheet, ThemeColors, LIGHT_THEME, DARK_THEME
from laptop.ui.icons import get_svg_icon, get_svg_pixmap
from laptop.ui.status_pill import StatusPill
from laptop.ui.stat_card import StatCard
from laptop.ui.primary_button import PrimaryActionButton
from laptop.ui.header import HeaderWidget
from laptop.ui.footer import FooterWidget
from laptop.ui.setup_screen import SetupScreen
from laptop.ui.settings_dialog import SettingsDialog
from laptop.ui.test_wake_dialog import TestWakeDialog
from laptop.ui.diagnostics_dialog import DiagnosticsDialog
from laptop.worker import DashboardWorker

def check_laptop_kit_manifest() -> Optional[str]:
    """Check manifest.json in kit directory to detect outdated or modified files."""
    # Only verify in deployed kit bundles; ignore in active git development workspace
    if (Path(__file__).resolve().parent.parent / ".git").exists():
        return None
    candidate_manifests = [
        Path(__file__).resolve().parent.parent / "manifest.json",
        Path(__file__).resolve().parent / "manifest.json",
        Path.cwd() / "manifest.json"
    ]
    manifest_file = None
    for m in candidate_manifests:
        if m.exists():
            manifest_file = m
            break

    if not manifest_file:
        return None

    try:
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        files = data.get("files", {})
        base_dir = manifest_file.parent
        mismatches = []
        for rel_path, expected_hash in files.items():
            target = base_dir / rel_path
            if not target.exists():
                mismatches.append(f"Missing: {rel_path}")
                continue
            h = hashlib.sha256(target.read_bytes()).hexdigest()
            if h != expected_hash:
                mismatches.append(f"Modified: {rel_path}")

        if mismatches:
            return "Warning: Some files appear outdated or modified. Please re-extract the latest Laptop Kit."
    except Exception:
        pass
    return None


class SegmentedControl(QFrame):
    """Clean 3-option horizontal segmented control with pill buttons."""
    selection_changed = Signal(int)

    def __init__(self, options: list[str], current_index: int = 0, theme: ThemeColors = None, parent=None):
        super().__init__(parent)
        self.options = options
        self.current_index = current_index
        self.theme = theme
        self.buttons: list[QPushButton] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        for i, opt in enumerate(options):
            btn = QPushButton(opt, self)
            btn.setFixedHeight(34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _, idx=i: self.set_index(idx))
            self.buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch()
        self._update_styles()

    def set_index(self, index: int):
        if 0 <= index < len(self.buttons):
            self.current_index = index
            self._update_styles()
            self.selection_changed.emit(index)

    def update_theme(self, theme: ThemeColors):
        self.theme = theme
        self._update_styles()

    def _update_styles(self):
        if not self.theme:
            return
        for i, btn in enumerate(self.buttons):
            if i == self.current_index:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {self.theme.accent};
                        color: #FFFFFF;
                        font-weight: 600;
                        font-size: 13px;
                        border-radius: 6px;
                        border: none;
                        padding: 0 16px;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        color: {self.theme.text_secondary};
                        font-weight: 500;
                        font-size: 13px;
                        border-radius: 6px;
                        border: 1px solid {self.theme.card_border};
                        padding: 0 16px;
                    }}
                    QPushButton:hover {{
                        background-color: {self.theme.card_border};
                        color: {self.theme.text_primary};
                    }}
                """)


class LaptopDashboardWindow(QMainWindow):
    def __init__(self, config_dir: Optional[Path] = None, force_setup: bool = False):
        super().__init__()
        self.setWindowTitle("NexWake")
        icon_candidates = [
            _PARENT_DIR / "assets" / "icons" / "nexwake.ico",
            _THIS_DIR / "assets" / "icons" / "nexwake.ico",
            Path("assets/icons/nexwake.ico")
        ]
        for ic in icon_candidates:
            if ic.exists():
                self.setWindowIcon(QIcon(str(ic)))
                break
        self.setMinimumSize(840, 520)
        self.resize(1020, 640)

        self.config_store = ConfigStore(config_dir=config_dir)
        self.theme = get_theme(self.config_store.config.theme_mode)

        self._current_state: Optional[SystemStateResult] = None
        self._last_seen_time: Optional[float] = None
        self._last_esp_seen_time: Optional[float] = None
        self._last_esp_status: Optional[ESPStatus] = None
        self._test_wake_dialog: Optional[TestWakeDialog] = None
        self.worker_thread: Optional[QThread] = None
        self.worker: Optional[DashboardWorker] = None

        self._init_ui(force_setup)
        self.apply_theme(self.theme)

    def _init_ui(self, force_setup: bool):
        # Root Stacked Widget (Page 0: Setup Screen, Page 1: Main Shell with Sidebar)
        self.stack = QStackedWidget(self)
        self.setCentralWidget(self.stack)

        # 1. Setup Page (First Launch)
        self.setup_screen = SetupScreen(self.config_store, self)
        self.setup_screen.setup_completed.connect(self._on_setup_completed)
        self.setup_screen.manual_config_requested.connect(self._open_settings)
        self.stack.addWidget(self.setup_screen)

        # 2. Main Shell (Sidebar on left + Scrollable Content on right)
        self.shell_widget = QWidget(self)
        shell_layout = QHBoxLayout(self.shell_widget)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        # Sidebar (220px fixed width, bg-sidebar)
        self.sidebar = QWidget(self.shell_widget)
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(220)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(12, 16, 12, 16)
        sidebar_layout.setSpacing(12)

        # App Brand Header
        brand_layout = QHBoxLayout()
        brand_layout.setSpacing(8)
        lbl_logo = QLabel(self.sidebar)
        lbl_logo.setPixmap(get_svg_pixmap("zap", color=self.theme.accent, size=18))
        lbl_brand = QLabel("NexWake", self.sidebar)
        lbl_brand.setStyleSheet("font-size: 16px; font-weight: 700; letter-spacing: 0.3px;")
        brand_layout.addWidget(lbl_logo)
        brand_layout.addWidget(lbl_brand)
        brand_layout.addStretch()
        sidebar_layout.addLayout(brand_layout)

        # Navigation List (36px items, 16px icons)
        self.nav_list = QListWidget(self.sidebar)
        self.nav_list.setObjectName("NavList")
        self.nav_list.setIconSize(QSize(16, 16))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        nav_items = [
            ("Dashboard", "desktop"),
            ("Test Wake", "zap"),
            ("Diagnostics", "check_circle"),
            ("Settings", "gear")
        ]

        for label, icon_name in nav_items:
            item = QListWidgetItem(get_svg_icon(icon_name, color=self.theme.text_secondary, size=16), label)
            self.nav_list.addItem(item)

        self.nav_list.currentRowChanged.connect(self._on_nav_item_selected)
        sidebar_layout.addWidget(self.nav_list, stretch=1)

        # Bottom Theme Toggle Button
        theme_row = QHBoxLayout()
        theme_row.setContentsMargins(4, 0, 4, 0)
        self.btn_theme_toggle = QPushButton(f"Theme: {self.theme.name.capitalize()}", self.sidebar)
        self.btn_theme_toggle.setProperty("class", "btn-small")
        self.btn_theme_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        theme_row.addWidget(self.btn_theme_toggle)
        sidebar_layout.addLayout(theme_row)

        shell_layout.addWidget(self.sidebar)

        # Scrollable Content Area (Padding 24px all around)
        self.scroll_area = QScrollArea(self.shell_widget)
        self.scroll_area.setObjectName("DashboardScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        self.dashboard_page = QWidget(self.scroll_area)
        self.dashboard_page.setObjectName("DashboardPage")
        dash_layout = QVBoxLayout(self.dashboard_page)
        dash_layout.setContentsMargins(24, 24, 24, 24)
        dash_layout.setSpacing(16)

        # Top Header (PC Name & Subtitle for backward compatibility)
        self.header = HeaderWidget(pc_name=self.config_store.config.pc_display_name, parent=self)
        self.header.setVisible(False)  # We integrate status into the new prominent PC Status Card
        dash_layout.addWidget(self.header)

        # Manifest Integrity Warning Banner
        manifest_warning = check_laptop_kit_manifest()
        self.banner_manifest = QLabel(manifest_warning or "", self.dashboard_page)
        self.banner_manifest.setStyleSheet(
            f"background-color: {self.theme.warning_bg}; color: {self.theme.warning_text}; "
            f"border: 1px solid {self.theme.card_border}; border-left: 4px solid #D97706; "
            f"border-radius: 6px; padding: 10px 14px; font-weight: 600; font-size: 13px;"
        )
        self.banner_manifest.setAlignment(Qt.AlignCenter)
        self.banner_manifest.setVisible(bool(manifest_warning))
        dash_layout.addWidget(self.banner_manifest)

        # Dependency Error Banner (In-app error if background pip install failed)
        dep_error = None
        if os.environ.get("DEP_INSTALL_FAILED") == "1":
            dep_error = "Warning: Automatic dependency installation failed. Please check your internet connection."
        self.banner_dep_error = QLabel(dep_error or "", self.dashboard_page)
        self.banner_dep_error.setStyleSheet(
            f"background-color: {self.theme.danger_bg}; color: {self.theme.danger_text}; "
            f"border: 1px solid {self.theme.danger_border}; border-left: 4px solid #DC2626; "
            f"border-radius: 6px; padding: 10px 14px; font-weight: 600; font-size: 13px;"
        )
        self.banner_dep_error.setAlignment(Qt.AlignCenter)
        self.banner_dep_error.setWordWrap(True)
        self.banner_dep_error.setVisible(bool(dep_error))
        dash_layout.addWidget(self.banner_dep_error)

        # Fallback & Sign-in Screen Notice Banner
        self.banner_display_notice = QLabel("", self.dashboard_page)
        self.banner_display_notice.setStyleSheet(
            f"background-color: {self.theme.warning_bg}; color: {self.theme.warning_text}; "
            f"border: 1px solid {self.theme.card_border}; border-left: 4px solid #D97706; "
            f"border-radius: 6px; padding: 10px 14px; font-weight: 600; font-size: 13px;"
        )
        self.banner_display_notice.setAlignment(Qt.AlignCenter)
        self.banner_display_notice.setWordWrap(True)
        self.banner_display_notice.setVisible(False)
        dash_layout.addWidget(self.banner_display_notice)

        # 1. Tier 1 Idle Warning Banner
        self.banner_idle_warning = QFrame(self.dashboard_page)
        self.banner_idle_warning.setObjectName("IdleWarningBanner")
        self.banner_idle_warning.setStyleSheet(f"""
            #IdleWarningBanner {{
                background-color: {self.theme.warning_bg};
                border: 1px solid {self.theme.card_border};
                border-left: 4px solid #D97706;
                border-radius: 6px;
            }}
        """)
        idle_layout = QHBoxLayout(self.banner_idle_warning)
        idle_layout.setContentsMargins(14, 10, 14, 10)
        idle_layout.setSpacing(12)

        self.lbl_idle_warn_icon = QLabel(self.banner_idle_warning)
        self.lbl_idle_warn_icon.setPixmap(get_svg_pixmap("alert_triangle", color=self.theme.warning_text, size=18))

        self.lbl_idle_warn_text = QLabel("PC is idle and will shut down soon.", self.banner_idle_warning)
        self.lbl_idle_warn_text.setStyleSheet(f"color: {self.theme.warning_text}; font-weight: 600; font-size: 13px;")
        self.lbl_idle_warn_text.setWordWrap(True)

        self.btn_keep_on = QPushButton("Keep On", self.banner_idle_warning)
        self.btn_keep_on.setFixedHeight(30)
        self.btn_keep_on.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid {self.theme.accent};
                color: {self.theme.accent};
                font-weight: 600;
                font-size: 12px;
                border-radius: 4px;
                padding: 4px 14px;
            }}
            QPushButton:hover {{
                background-color: {self.theme.accent_soft};
            }}
        """)
        self.btn_keep_on.clicked.connect(self._on_keep_on_clicked)

        self.btn_dismiss_idle = QPushButton("✕", self.banner_idle_warning)
        self.btn_dismiss_idle.setFixedSize(24, 24)
        self.btn_dismiss_idle.setStyleSheet(f"color: {self.theme.warning_text}; font-weight: 700; border: none; font-size: 14px;")
        self.btn_dismiss_idle.clicked.connect(self.banner_idle_warning.hide)

        idle_layout.addWidget(self.lbl_idle_warn_icon)
        idle_layout.addWidget(self.lbl_idle_warn_text, stretch=1)
        idle_layout.addWidget(self.btn_keep_on)
        idle_layout.addWidget(self.btn_dismiss_idle)
        self.banner_idle_warning.setVisible(False)
        dash_layout.addWidget(self.banner_idle_warning)

        # 2. Prominent PC Status Card (10px radius, 16px padding)
        self.pc_status_card = QFrame(self.dashboard_page)
        self.pc_status_card.setObjectName("PCStatusCard")
        pc_card_layout = QVBoxLayout(self.pc_status_card)
        pc_card_layout.setSpacing(14)

        # Top row: Hostname & Large Status Pill
        card_header_row = QHBoxLayout()
        name_box = QVBoxLayout()
        name_box.setSpacing(2)

        self.lbl_pc_name = QLabel(self.config_store.config.pc_display_name or "My Host PC", self.pc_status_card)
        self.lbl_pc_name.setStyleSheet("font-size: 18px; font-weight: 700;")

        self.lbl_pc_sub = QLabel("Mercury H81 · Realtek PCIe FE · Unattended Host", self.pc_status_card)
        self.lbl_pc_sub.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")

        name_box.addWidget(self.lbl_pc_name)
        name_box.addWidget(self.lbl_pc_sub)
        card_header_row.addLayout(name_box)
        card_header_row.addStretch()

        self.status_pill = StatusPill(self.pc_status_card, is_large=True)
        card_header_row.addWidget(self.status_pill)
        pc_card_layout.addLayout(card_header_row)

        # Stats row below name: 3 equal columns (CPU, RAM, Uptime)
        self.stats_container = QWidget(self.pc_status_card)
        stats_layout = QHBoxLayout(self.stats_container)
        stats_layout.setContentsMargins(0, 4, 0, 4)
        stats_layout.setSpacing(12)

        self.card_cpu = StatCard("CPU Load", "cpu", self.stats_container)
        self.card_ram = StatCard("RAM Usage", "ram", self.stats_container)
        self.card_uptime = StatCard("Uptime", "clock", self.stats_container)
        self.card_id = StatCard("RustDesk ID", "key", self.stats_container)
        self.card_id.setVisible(False)  # Hidden from 3-column view, accessible via diagnostics

        stats_layout.addWidget(self.card_cpu, stretch=1)
        stats_layout.addWidget(self.card_ram, stretch=1)
        stats_layout.addWidget(self.card_uptime, stretch=1)
        pc_card_layout.addWidget(self.stats_container)

        # Off Message Banner / Last Seen Row
        self.off_banner = QFrame(self.pc_status_card)
        off_layout = QVBoxLayout(self.off_banner)
        off_layout.setContentsMargins(8, 8, 8, 8)
        self.lbl_off_msg = QLabel("Desktop PC is powered down.\nPress 'Wake PC' to cold-boot via ESP32.", self.off_banner)
        self.lbl_off_msg.setAlignment(Qt.AlignCenter)
        self.lbl_off_msg.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        off_layout.addWidget(self.lbl_off_msg)
        pc_card_layout.addWidget(self.off_banner)

        # Dynamic Primary Action Button (40px height, accent filled, 14px weight 600)
        action_box = QVBoxLayout()
        action_box.setSpacing(8)

        self.btn_main_action = QPushButton("Connect", self.pc_status_card)
        self.btn_main_action.setFixedHeight(40)
        self.btn_main_action.setProperty("class", "btn-primary")
        self.btn_main_action.setCursor(Qt.PointingHandCursor)
        self.btn_main_action.clicked.connect(self._on_main_action_clicked)
        action_box.addWidget(self.btn_main_action)

        # Secondary / Connect Anyway Row
        self.btn_connect_anyway = QPushButton("Connect anyway (skip wake check)", self.pc_status_card)
        self.btn_connect_anyway.setFixedHeight(32)
        self.btn_connect_anyway.setProperty("class", "btn-secondary")
        self.btn_connect_anyway.setCursor(Qt.PointingHandCursor)
        self.btn_connect_anyway.clicked.connect(self._on_connect_anyway_clicked)
        self.btn_connect_anyway.hide()
        action_box.addWidget(self.btn_connect_anyway)

        self.lbl_last_seen = QLabel("", self.pc_status_card)
        self.lbl_last_seen.setAlignment(Qt.AlignCenter)
        self.lbl_last_seen.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")
        action_box.addWidget(self.lbl_last_seen)

        pc_card_layout.addLayout(action_box)

        # Internal PrimaryActionButton instance for wake-step concurrency logic
        self.primary_btn = PrimaryActionButton(self)
        self.primary_btn.setVisible(False)
        self.primary_btn.action_clicked.connect(self._on_primary_action_clicked)
        self.primary_btn.connect_anyway_clicked.connect(self._on_connect_anyway_clicked)
        dash_layout.addWidget(self.primary_btn)

        dash_layout.addWidget(self.pc_status_card)

        # MIDDLE SECTION — ESP32 Status (Always visible, Online green pill / Offline grey pill, last seen timestamp)
        self.card_esp32_status = QFrame(self.dashboard_page)
        self.card_esp32_status.setObjectName("ESP32StatusCard")
        esp_layout = QVBoxLayout(self.card_esp32_status)
        esp_layout.setContentsMargins(16, 12, 16, 12)
        esp_layout.setSpacing(6)

        esp_header_row = QHBoxLayout()
        esp_title_box = QVBoxLayout()
        esp_title_box.setSpacing(2)

        self.lbl_esp32_title = QLabel("ESP32 Wake Hardware", self.card_esp32_status)
        self.lbl_esp32_title.setStyleSheet("font-size: 15px; font-weight: 600;")

        self.lbl_esp32_sub = QLabel("Dynamic Wake-on-LAN Broadcast · 2.4 GHz WiFi", self.card_esp32_status)
        self.lbl_esp32_sub.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")

        esp_title_box.addWidget(self.lbl_esp32_title)
        esp_title_box.addWidget(self.lbl_esp32_sub)
        esp_header_row.addLayout(esp_title_box)
        esp_header_row.addStretch()

        self.esp32_status_pill = StatusPill(self.card_esp32_status, is_large=False)
        self.esp32_status_pill.set_state("Offline", "neutral", "wifi_off", self.theme)
        esp_header_row.addWidget(self.esp32_status_pill)
        esp_layout.addLayout(esp_header_row)

        self.lbl_esp32_last_seen = QLabel("Last seen: Offline (No recent heartbeat)", self.card_esp32_status)
        self.lbl_esp32_last_seen.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 12px;")
        esp_layout.addWidget(self.lbl_esp32_last_seen)

        dash_layout.addWidget(self.card_esp32_status)

        # BOTTOM SECTION — Screen Adaptation (Display Mode): 3-option Segmented Control
        self.card_display_mode = QFrame(self.dashboard_page)
        self.card_display_mode.setObjectName("DisplayModeCard")
        mode_layout = QVBoxLayout(self.card_display_mode)
        mode_layout.setContentsMargins(16, 12, 16, 12)
        mode_layout.setSpacing(8)

        self.lbl_mode_title = QLabel("Screen Adaptation (Display Mode)", self.card_display_mode)
        self.lbl_mode_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        mode_layout.addWidget(self.lbl_mode_title)

        cur_disp = getattr(self.config_store.config, "display_mode", "match")
        init_idx = 1 if cur_disp == "scale" else (2 if cur_disp == "off" else 0)

        self.segmented_display_mode = SegmentedControl(
            options=["Match laptop screen", "Scale to fit", "Off"],
            current_index=init_idx,
            theme=self.theme,
            parent=self.card_display_mode
        )
        self.segmented_display_mode.selection_changed.connect(self._on_segmented_mode_changed)
        mode_layout.addWidget(self.segmented_display_mode)

        # Hidden combo box kept for strict backward compatibility with existing tests
        self.combo_dash_display_mode = QComboBox(self.card_display_mode)
        self.combo_dash_display_mode.addItems(["match", "scale", "off"])
        self.combo_dash_display_mode.setCurrentIndex(init_idx)
        self.combo_dash_display_mode.setVisible(False)
        mode_layout.addWidget(self.combo_dash_display_mode)

        self.lbl_dash_display_caption = QLabel("", self.card_display_mode)
        self.lbl_dash_display_caption.setStyleSheet(f"font-size: 12px; color: {self.theme.text_secondary};")
        self.lbl_dash_display_caption.setWordWrap(True)
        self._update_dash_display_caption(init_idx)
        mode_layout.addWidget(self.lbl_dash_display_caption)

        dash_layout.addWidget(self.card_display_mode)

        # 4. Collapsible Activity & Connection Logs Section (Collapsed by default)
        logs_card = QFrame(self.dashboard_page)
        logs_card.setObjectName("LogsCard")
        logs_layout = QVBoxLayout(logs_card)
        logs_layout.setSpacing(10)

        logs_header_row = QHBoxLayout()
        self.btn_toggle_logs = QPushButton("▶  View activity and connection logs", logs_card)
        self.btn_toggle_logs.setFixedHeight(30)
        self.btn_toggle_logs.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_logs.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid {self.theme.card_border};
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 13px;
                font-weight: 600;
                color: {self.theme.text_primary};
                text-align: left;
            }}
            QPushButton:hover {{
                background-color: {self.theme.card_border};
            }}
        """)
        self.btn_toggle_logs.clicked.connect(self._toggle_logs)
        logs_header_row.addWidget(self.btn_toggle_logs)
        logs_header_row.addStretch()
        logs_layout.addLayout(logs_header_row)

        self.txt_logs = QPlainTextEdit(logs_card)
        self.txt_logs.setReadOnly(True)
        self.txt_logs.setMaximumHeight(160)
        self.txt_logs.setStyleSheet(f"""
            QPlainTextEdit {{
                background-color: #0D1117;
                color: #4ADE80;
                font-family: {FONT_MONO};
                font-size: 12px;
                border: 1px solid #30363D;
                border-radius: 6px;
                padding: 10px;
            }}
        """)
        self.txt_logs.setVisible(False)
        logs_layout.addWidget(self.txt_logs)

        dash_layout.addWidget(logs_card)
        dash_layout.addStretch()

        # Footer Widget (ESP32 Pill & Quick Status)
        self.footer = FooterWidget(self)
        self.footer.setVisible(False)  # Integrated into sidebar
        dash_layout.addWidget(self.footer)

        self.scroll_area.setWidget(self.dashboard_page)
        shell_layout.addWidget(self.scroll_area, stretch=1)
        self.stack.addWidget(self.shell_widget)

        # Check Initial Setup
        if force_setup or not self.config_store.is_configured():
            self.stack.setCurrentIndex(0)
            self.setup_screen.update_theme(self.theme)
        else:
            self.stack.setCurrentIndex(1)
            self.nav_list.setCurrentRow(0)
            if self.config_store.get_pairing_key() and (not self.config_store.get_rustdesk_password()):
                self.config_store.sync_rustdesk_password(self.config_store.config.pw_version or 1)
            self._start_worker()

    def _toggle_logs(self):
        is_visible = self.txt_logs.isVisible()
        self.txt_logs.setVisible(not is_visible)
        if not is_visible:
            self.btn_toggle_logs.setText("▼  Hide activity and connection logs")
        else:
            self.btn_toggle_logs.setText("▶  View activity and connection logs")

    def _append_log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.txt_logs.appendPlainText(f"[{ts}] {msg}")

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.setStyleSheet(generate_stylesheet(theme))
        self.sidebar.setStyleSheet(f"#Sidebar {{ background-color: {theme.sidebar_bg}; border-right: 1px solid {theme.card_border}; }}")
        if hasattr(self, "scroll_area"):
            self.scroll_area.setStyleSheet(f"#DashboardScrollArea {{ background-color: {theme.window_bg}; border: none; }}")
        if hasattr(self, "dashboard_page"):
            self.dashboard_page.setStyleSheet(f"#DashboardPage {{ background-color: {theme.window_bg}; }}")
        self.btn_theme_toggle.setText(f"Theme: {theme.name.capitalize()}")
        self.segmented_display_mode.update_theme(theme)
        if hasattr(self, "lbl_pc_name"):
            self.lbl_pc_name.setStyleSheet(f"color: {theme.text_primary}; font-size: 18px; font-weight: 700;")
        if hasattr(self, "lbl_pc_sub"):
            self.lbl_pc_sub.setStyleSheet(f"color: {theme.text_secondary}; font-size: 12px;")
        if hasattr(self, "card_cpu"):
            self.card_cpu.update_data(self.card_cpu.value_label.text(), self.card_cpu.subtitle_label.text(), theme=theme)
            self.card_ram.update_data(self.card_ram.value_label.text(), self.card_ram.subtitle_label.text(), theme=theme)
            self.card_uptime.update_data(self.card_uptime.value_label.text(), self.card_uptime.subtitle_label.text(), theme=theme)
        if hasattr(self, "status_pill") and self._current_state:
            self.status_pill.set_state(
                label=self._current_state.pill_label,
                style=self._current_state.pill_style,
                icon_name=self._current_state.icon_name,
                theme=theme
            )
        if hasattr(self, "card_esp32_status"):
            self.lbl_esp32_title.setStyleSheet(f"color: {theme.text_primary}; font-size: 15px; font-weight: 600;")
            self.lbl_esp32_sub.setStyleSheet(f"color: {theme.text_secondary}; font-size: 12px;")
            self.lbl_esp32_last_seen.setStyleSheet(f"color: {theme.text_secondary}; font-size: 12px;")
            is_esp_online = bool(self._last_esp_status and self._last_esp_status.state == ESPState.ONLINE)
            self.esp32_status_pill.set_state(
                "Online" if is_esp_online else "Offline",
                "success" if is_esp_online else "neutral",
                "wifi" if is_esp_online else "wifi_off",
                theme
            )
        if hasattr(self, "lbl_mode_title"):
            self.lbl_mode_title.setStyleSheet(f"color: {theme.text_primary}; font-size: 15px; font-weight: 600;")
        if hasattr(self, "lbl_dash_display_caption"):
            self.lbl_dash_display_caption.setStyleSheet(f"color: {theme.text_secondary}; font-size: 12px;")
        if hasattr(self, "banner_dep_error"):
            self.banner_dep_error.setStyleSheet(
                f"background-color: {theme.danger_bg}; color: {theme.danger_text}; "
                f"border: 1px solid {theme.danger_border}; border-left: 4px solid #DC2626; "
                f"border-radius: 6px; padding: 10px 14px; font-weight: 600; font-size: 13px;"
            )

    def _toggle_theme(self):
        new_theme = DARK_THEME if self.theme.name == "light" else LIGHT_THEME
        self.apply_theme(new_theme)
        self.config_store.config.theme_mode = new_theme.name
        self.config_store.save()

    def _on_nav_item_selected(self, row: int):
        if row == 0:
            pass  # Already on Dashboard view
        elif row == 1:
            self.nav_list.blockSignals(True)
            self.nav_list.setCurrentRow(0)
            self.nav_list.blockSignals(False)
            self._open_test_wake()
        elif row == 2:
            self.nav_list.blockSignals(True)
            self.nav_list.setCurrentRow(0)
            self.nav_list.blockSignals(False)
            self._open_diagnostics()
        elif row == 3:
            self.nav_list.blockSignals(True)
            self.nav_list.setCurrentRow(0)
            self.nav_list.blockSignals(False)
            self._open_settings()

    def _start_worker(self):
        if self.worker_thread is not None:
            return

        self.worker_thread = QThread(self)
        self.worker = DashboardWorker(self.config_store)
        self.worker.moveToThread(self.worker_thread)

        self.worker_thread.started.connect(self.worker.start)
        self.worker.state_evaluated.connect(self._on_state_evaluated)
        self.worker.pc_heartbeat_received.connect(self._on_pc_heartbeat)
        self.worker.esp_status_received.connect(self._on_esp_status)
        self.worker.wake_completed.connect(self._on_wake_completed)
        self.worker.display_notice_updated.connect(self._on_display_notice_updated)

        self.worker_thread.start()
        self._append_log("Dashboard background worker started.")

    def _stop_worker(self):
        if self.worker:
            self.worker.stop()
        if self.worker_thread:
            self.worker_thread.quit()
            self.worker_thread.wait(2000)
            self.worker_thread = None
            self.worker = None
        self._append_log("Dashboard background worker stopped.")

    @Slot(SystemStateResult)
    def _on_state_evaluated(self, result: SystemStateResult):
        self._current_state = result
        self.header.update_state(result, self.theme)
        cached_id = self.config_store.config.last_rustdesk_id
        self.primary_btn.update_state(result, self.theme, cached_rd_id=cached_id)

        # Update Status Pill
        self.status_pill.set_state(
            label=result.pill_label,
            style=result.pill_style,
            icon_name=result.icon_name,
            theme=self.theme
        )

        # Update Middle Section ESP32 Status
        if hasattr(self, "esp32_status_pill"):
            esp = self._last_esp_status
            is_esp_online = bool(esp and esp.state == ESPState.ONLINE)
            self.esp32_status_pill.set_state(
                "Online" if is_esp_online else "Offline",
                "success" if is_esp_online else "neutral",
                "wifi" if is_esp_online else "wifi_off",
                self.theme
            )
            if is_esp_online:
                self.lbl_esp32_last_seen.setText("Last seen: Online & Listening")
            elif esp and esp.state == ESPState.OFFLINE:
                self.lbl_esp32_last_seen.setText("Last seen: Offline (LWT / Disconnected)")
            elif self._last_esp_seen_time:
                mins_esp = int((time.time() - self._last_esp_seen_time) / 60)
                self.lbl_esp32_last_seen.setText(f"Last seen: {mins_esp}m ago")
            else:
                self.lbl_esp32_last_seen.setText("Last seen: Waiting for status...")

        state = result.state
        if state == DeviceState.ON:
            self.stats_container.setVisible(True)
            self.off_banner.setVisible(False)
            self.btn_main_action.setText("Connect")
            self.btn_main_action.setEnabled(True)
            self.btn_connect_anyway.hide()
            self.lbl_last_seen.setText("Desktop PC is online and ready for connection.")
        elif state == DeviceState.WAKING:
            self.stats_container.setVisible(False)
            self.off_banner.setVisible(True)
            self.lbl_off_msg.setText("Desktop PC is cold-booting from ACPI S5...\nWaiting for Windows background reporter.")
            self.btn_main_action.setText("Cancel Wake")
            self.btn_main_action.setEnabled(True)
            self.btn_connect_anyway.show()
            self.lbl_last_seen.setText("Sending Wake-on-LAN packets via ESP32...")
        else:
            self.stats_container.setVisible(False)
            self.off_banner.setVisible(True)
            self.btn_main_action.setText("Wake PC")
            self.btn_main_action.setEnabled(True)
            self.btn_connect_anyway.show()

            if self._last_seen_time:
                mins_ago = int((time.time() - self._last_seen_time) / 60)
                self.lbl_last_seen.setText(f"Last seen: {mins_ago} minutes ago")
            else:
                self.lbl_last_seen.setText("Last seen: Offline (No recent heartbeat)")

            if state == DeviceState.UNKNOWN:
                self.lbl_off_msg.setText("PC: No status received yet.\nThe PC may be off, or the status agent may not be running. Press 'Wake PC'.")
            elif state == DeviceState.NOT_RESPONDING:
                self.lbl_off_msg.setText("PC is not responding to heartbeat check.\nIt may be sleeping, locked, or frozen.")
            elif state == DeviceState.CANT_WAKE_ESP_OFFLINE:
                self.lbl_off_msg.setText("ESP32 hardware is offline.\nEnsure it is plugged into USB power and connected to 2.4 GHz WiFi.")
            else:
                self.lbl_off_msg.setText("Desktop PC is powered down.\nPress 'Wake PC' to cold-boot via ESP32.")

    @Slot(PCHeartbeat)
    def _on_pc_heartbeat(self, hb: PCHeartbeat):
        self._last_seen_time = time.time()
        up_s = hb.uptime_seconds or 0
        h, rem = divmod(up_s, 3600)
        m, s = divmod(rem, 60)
        uptime_str = f"{h}h {m}m" if h > 0 else f"{m}m {s}s"

        self.card_cpu.update_data(
            value=f"{hb.cpu_percent:.1f}%" if hb.cpu_percent is not None else "--",
            subtitle="Host system load",
            theme=self.theme
        )
        self.card_ram.update_data(
            value=f"{hb.ram_percent:.1f}%" if hb.ram_percent is not None else "--",
            subtitle="System memory active",
            theme=self.theme
        )
        self.card_uptime.update_data(
            value=uptime_str,
            subtitle="Windows session uptime",
            theme=self.theme
        )
        self.card_id.update_data(
            value=hb.rustdesk_id or "--",
            subtitle="Target RustDesk ID",
            theme=self.theme
        )

        if self._test_wake_dialog and hb.state == "online":
            self._test_wake_dialog.on_pc_booted()

        # Handle Tier 1 Idle Warning Banner
        if hb.state == "idle_warning":
            reason = hb.reason or "No activity for 30 minutes. PC will shut down soon if still idle."
            self.lbl_idle_warn_text.setText(f"⚠️ {reason}")
            self.banner_idle_warning.show()
            self._append_log(f"Idle Warning: {reason}")
        elif hb.state in ("online", "shutting_down", "offline"):
            self.banner_idle_warning.hide()
            if hb.state == "online":
                self._append_log(f"Heartbeat received: CPU {hb.cpu_percent}%, RAM {hb.ram_percent}%, Uptime {uptime_str}")

    def _on_keep_on_clicked(self):
        """User clicked 'Keep On' to reset warning and snooze shutdown."""
        if self.worker:
            self.worker.send_keep_alive()
        self.banner_idle_warning.hide()
        self._append_log("User clicked 'Keep On'. Idle timer snoozed by 30 minutes.")

    @Slot(ESPStatus)
    def _on_esp_status(self, esp: ESPStatus):
        self._last_esp_status = esp
        self._last_esp_seen_time = esp.received_at or time.time()
        self.footer.update_esp_status(esp, self.theme)
        if hasattr(self, "esp32_status_pill"):
            is_online = (esp.state == ESPState.ONLINE) if hasattr(esp, "state") else bool(getattr(esp, "is_online", False))
            if is_online:
                self.esp32_status_pill.set_state("Online", "success", "wifi", self.theme)
                self.lbl_esp32_last_seen.setText("Last seen: Online (Connected to broker)")
            elif getattr(esp, "state", None) == ESPState.OFFLINE:
                self.esp32_status_pill.set_state("Offline", "neutral", "wifi_off", self.theme)
                self.lbl_esp32_last_seen.setText("Last seen: Offline (LWT / Disconnected)")
            else:
                self.esp32_status_pill.set_state("Offline", "neutral", "wifi_off", self.theme)
                self.lbl_esp32_last_seen.setText("Last seen: Waiting for status...")

    @Slot(bool, str)
    def _on_wake_completed(self, success: bool, message: str):
        self._append_log(f"Wake completed: success={success}, msg={message}")
        if not success:
            QMessageBox.warning(
                self,
                "Wake Notification",
                f"What happened:\n{message}\n\nWhat to do next:\nCheck that the desktop PC's power supply switch is ON and the Ethernet cable is connected."
            )
            if self._test_wake_dialog:
                self._test_wake_dialog.on_timeout(message)

    def _on_main_action_clicked(self):
        if not self._current_state or not self.worker:
            return
        state = self._current_state.state
        if state == DeviceState.ON:
            self._append_log("Launching direct RustDesk session...")
            self.worker.trigger_direct_connect()
        elif state == DeviceState.WAKING:
            self._append_log("Cancelling wake sequence...")
            self.worker.cancel_wake()
        else:
            self._append_log("Triggering wake-and-connect sequence...")
            self.worker.trigger_wake_and_connect()

    def _on_primary_action_clicked(self):
        self._on_main_action_clicked()

    def _on_connect_anyway_clicked(self):
        """User pressed 'Connect anyway' to launch RustDesk directly using cached ID."""
        if self.worker:
            self._append_log("User clicked 'Connect anyway'. Launching RustDesk with cached ID...")
            self.worker.trigger_direct_connect()

    def _on_setup_completed(self):
        self.stack.setCurrentIndex(1)
        self.header.set_pc_name(self.config_store.config.pc_display_name)
        self.lbl_pc_name.setText(self.config_store.config.pc_display_name)
        self._start_worker()

    def _open_settings(self):
        dlg = SettingsDialog(self.config_store, self.theme, self)
        dlg.settings_saved.connect(self._on_settings_saved)
        dlg.exec()

    def _update_dash_display_caption(self, index: int):
        if index == 0:
            self.lbl_dash_display_caption.setText(
                "Match laptop screen: Automatically switches PC to 1366x768 while connected. Restores to native 2560x1440 @ 180 Hz on disconnect."
            )
        elif index == 1:
            self.lbl_dash_display_caption.setText(
                "Scale to fit: Leaves PC screen untouched at 2560x1440 @ 180 Hz. Remote desktop is scaled to fit laptop screen."
            )
        else:
            self.lbl_dash_display_caption.setText(
                "Off: PC screen untouched. Remote desktop is shown in original 1:1 pixel mapping with scrollbars."
            )

    def _on_segmented_mode_changed(self, index: int):
        self._update_dash_display_caption(index)
        mode_map = {0: "match", 1: "scale", 2: "off"}
        new_mode = mode_map.get(index, "match")
        self.config_store.config.display_mode = new_mode
        self.config_store.config.scale_adaptive = (new_mode in ("match", "scale"))
        self.config_store.save()

        self.combo_dash_display_mode.blockSignals(True)
        self.combo_dash_display_mode.setCurrentIndex(index)
        self.combo_dash_display_mode.blockSignals(False)
        self._append_log(f"Screen adaptation changed to: {new_mode}")

    def _on_dash_display_mode_changed(self, index: int):
        self.segmented_display_mode.set_index(index)

    @Slot(str)
    def _on_display_notice_updated(self, msg: str):
        if msg:
            self.banner_display_notice.setText(msg)
            self.banner_display_notice.setVisible(True)
        else:
            self.banner_display_notice.setVisible(False)

    def _on_settings_saved(self):
        self.header.set_pc_name(self.config_store.config.pc_display_name)
        self.lbl_pc_name.setText(self.config_store.config.pc_display_name)
        cur_disp = getattr(self.config_store.config, "display_mode", "match")
        idx = 1 if cur_disp == "scale" else (2 if cur_disp == "off" else 0)
        self.segmented_display_mode.set_index(idx)
        self._stop_worker()
        self._start_worker()

    def _open_diagnostics(self):
        cfg = self.config_store.config
        is_conn = self.worker.mqtt_client.is_connected if (self.worker and self.worker.mqtt_client) else False
        last_err = self.worker.mqtt_client.last_error if (self.worker and self.worker.mqtt_client) else None
        raw_msgs = self.worker.mqtt_client.raw_messages if (self.worker and self.worker.mqtt_client) else {}
        pc_hb = self.worker.pc_heartbeat if self.worker else None
        esp_st = self.worker.esp_status if self.worker else None

        dlg = DiagnosticsDialog(
            theme=self.theme,
            broker_host=cfg.broker_host,
            broker_port=cfg.broker_port,
            device_id=cfg.device_id,
            is_connected=is_conn,
            last_error=last_err,
            raw_messages=raw_msgs,
            pc_heartbeat=pc_hb,
            esp_status=esp_st,
            current_state=self._current_state,
            config_store=self.config_store,
            parent=self
        )
        dlg.exec()

    def _open_test_wake(self):
        self._test_wake_dialog = TestWakeDialog(self.theme, self)
        self._test_wake_dialog.trigger_wake_requested.connect(self._on_test_wake_triggered)
        self._test_wake_dialog.exec()
        self._test_wake_dialog = None

    def _on_test_wake_triggered(self):
        if self.worker:
            self._append_log("Triggering test wake packet to ESP32...")
            self.worker.trigger_test_wake()

    def closeEvent(self, event):
        self._stop_worker()
        event.accept()

def run_app():
    parser = argparse.ArgumentParser(description="Remote PC Dashboard")
    parser.add_argument("--setup", action="store_true", help="Force display of the initial pairing setup screen")
    args, _ = parser.parse_known_args()

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    try:
        window = LaptopDashboardWindow(force_setup=args.setup)
        window.show()
        sys.exit(app.exec())
    except Exception as e:
        import traceback
        from PySide6.QtWidgets import QMessageBox
        err_text = traceback.format_exc()
        try:
            log_dir = Path.home() / ".nexwake" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "crash.log").write_text(err_text, encoding="utf-8")
        except Exception:
            pass
        QMessageBox.critical(None, "NexWake - Startup Error", f"A fatal error occurred during startup:\n\n{e}\n\nDetails saved to crash.log")
        sys.exit(1)

if __name__ == "__main__":
    run_app()
