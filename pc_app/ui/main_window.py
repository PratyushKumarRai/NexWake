"""
Remote PC: PC Setup Wizard & Management App (pc_app/ui/main_window.py)
Main window featuring sidebar navigation, UAC elevation banner, responsive scroll area,
and system tray lifecycle.
"""

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem,
    QStackedWidget, QLabel, QPushButton, QFrame, QScrollArea, QApplication
)
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QCloseEvent, QIcon

from pc_app.platforms.base import WakeConfigurator
from pc_app.ui.theme import ThemeColors, LIGHT_THEME, DARK_THEME, get_qss
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap
from pc_app.ui.tray import SystemTrayManager

from pc_app.ui.pages.wizard_page import HostSetupWizardPage
from pc_app.ui.pages.checklist_page import ReadinessChecklistPage
from pc_app.ui.pages.agent_page import AgentManagementPage
from pc_app.ui.pages.rustdesk_page import RustDeskManagementPage
from pc_app.ui.pages.laptops_page import PairedLaptopsPage
from pc_app.ui.pages.server_page import ServerConnectionPage
from pc_app.ui.pages.esp32_page import ESP32SetupPage
from pc_app.ui.pages.test_wake_page import TestWakePage
from pc_app.ui.pages.settings_page import SettingsPage

WORKSPACE_DIR = Path(__file__).resolve().parent.parent.parent

class PCMainWindow(QMainWindow):
    def __init__(self, configurator: WakeConfigurator, theme: ThemeColors = LIGHT_THEME, parent=None):
        super().__init__(parent)
        self.configurator = configurator
        self.theme = theme
        self.force_quit = False

        self.setWindowTitle("NexWake Host")
        icon_path = WORKSPACE_DIR / "assets" / "icons" / "nexwake.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1100, 720)
        self.setMinimumSize(960, 600)

        self._init_ui()
        self._init_tray()
        self.apply_theme(self.theme)

    def _init_ui(self):
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Top Elevation Banner (shown if not running as Administrator)
        self.banner = QFrame(central_widget)
        self.banner.setObjectName("ElevationBanner")
        banner_layout = QHBoxLayout(self.banner)
        banner_layout.setContentsMargins(14, 8, 14, 8)

        lbl_shield = QLabel(self.banner)
        lbl_shield.setPixmap(get_svg_pixmap("alert_triangle", color="#2563EB", size=18))

        lbl_banner_text = QLabel(
            "Administrator elevation required to modify network adapter properties, Fast Startup, and Windows services.",
            self.banner
        )
        lbl_banner_text.setWordWrap(True)
        lbl_banner_text.setStyleSheet("font-weight: 500; font-size: 12px;")

        self.btn_elevate = QPushButton("Restart as Administrator", self.banner)
        self.btn_elevate.setProperty("class", "btn-small")
        self.btn_elevate.clicked.connect(self._relaunch_elevated)

        banner_layout.addWidget(lbl_shield)
        banner_layout.addWidget(lbl_banner_text, stretch=1)
        banner_layout.addWidget(self.btn_elevate)

        root_layout.addWidget(self.banner)

        # Update banner visibility based on real elevation check
        if self.configurator.is_admin():
            self.banner.hide()
        else:
            self.banner.show()

        # 2. Main Body: Sidebar + Content Stack
        body_widget = QWidget(central_widget)
        body_layout = QHBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        # Sidebar (220px fixed width, bg-sidebar)
        sidebar = QWidget(body_widget)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 16, 12, 16)
        sidebar_layout.setSpacing(12)

        # App Brand Header
        brand_layout = QHBoxLayout()
        brand_layout.setSpacing(8)
        lbl_logo = QLabel(sidebar)
        lbl_logo.setPixmap(get_svg_pixmap("zap", color=self.theme.accent, size=18))
        self.lbl_logo = lbl_logo
        lbl_brand = QLabel("NexWake", sidebar)
        lbl_brand.setStyleSheet("font-size: 16px; font-weight: 700; letter-spacing: 0.3px;")
        brand_layout.addWidget(lbl_logo)
        brand_layout.addWidget(lbl_brand)
        brand_layout.addStretch()
        sidebar_layout.addLayout(brand_layout)

        # Navigation List (36px items, 16px icons, no horizontal scroll)
        self.nav_list = QListWidget(sidebar)
        self.nav_list.setObjectName("NavList")
        self.nav_list.setIconSize(QSize(16, 16))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.nav_items_def = [
            ("Setup Wizard", "zap"),
            ("Readiness Checklist", "checklist"),
            ("Status Agent (SYSTEM)", "shield"),
            ("RustDesk Remote", "desktop"),
            ("Paired Laptops", "key"),
            ("Server Connection", "server"),
            ("ESP32 Provisioning", "cpu"),
            ("Guided Wake Test", "zap"),
            ("Settings", "settings")
        ]

        for label, icon_name in self.nav_items_def:
            item = QListWidgetItem(get_svg_icon(icon_name, color=self.theme.text_secondary, size=16), label)
            self.nav_list.addItem(item)

        self.nav_list.currentRowChanged.connect(self._on_page_changed)
        sidebar_layout.addWidget(self.nav_list, stretch=1)

        # Footer Theme Toggle (Small toggle pill)
        theme_row = QHBoxLayout()
        theme_row.setContentsMargins(4, 0, 4, 0)
        self.btn_theme_toggle = QPushButton(f"Theme: {self.theme.name.capitalize()}", sidebar)
        self.btn_theme_toggle.setProperty("class", "btn-small")
        self.btn_theme_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        theme_row.addWidget(self.btn_theme_toggle)
        sidebar_layout.addLayout(theme_row)

        body_layout.addWidget(sidebar)

        # Content area: QStackedWidget directly in the body layout.
        # Each page is wrapped in its own vertical QScrollArea so content scrolls
        # independently and the stack fills the entire available width.
        self.stack = QStackedWidget(body_widget)

        def _wrap_in_scroll(page_widget):
            scroll = QScrollArea(self.stack)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page_widget)
            return scroll

        self.page_wizard = HostSetupWizardPage(self.configurator, self.theme, self)
        self.page_wizard.wizard_completed.connect(self._on_wizard_completed)
        self.page_checklist = ReadinessChecklistPage(self.configurator, self.theme, self)
        self.page_agent = AgentManagementPage(self.configurator, self.theme, self)
        self.page_rustdesk = RustDeskManagementPage(self.theme, self)
        self.page_laptops = PairedLaptopsPage(self.theme, self)
        self.page_server = ServerConnectionPage(self.theme, self)
        self.page_esp32 = ESP32SetupPage(self.configurator, self.theme, self)
        self.page_test_wake = TestWakePage(self.theme, self)
        self.page_settings = SettingsPage(self.theme, self)

        self.pages = [
            self.page_wizard,
            self.page_checklist,
            self.page_agent,
            self.page_rustdesk,
            self.page_laptops,
            self.page_server,
            self.page_esp32,
            self.page_test_wake,
            self.page_settings
        ]

        for p in self.pages:
            self.stack.addWidget(_wrap_in_scroll(p))

        body_layout.addWidget(self.stack, stretch=1)

        root_layout.addWidget(body_widget, stretch=1)

        has_config = (
            (Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets" / "broker_credentials.json").exists() or
            Path("C:/ProgramData/NexWake/secrets/broker_credentials.json").exists() or
            Path("C:/ProgramData/RemotePC/secrets/broker_credentials.json").exists() or
            (WORKSPACE_DIR / "secrets" / "broker_credentials.json").exists()
        )
        self.nav_list.setCurrentRow(1 if has_config else 0)

        # 30-Second Silent Watchdog Timer (BUG 3: verifies RemotePC_Agent task every 30s, restarts silently if stopped)
        self.watchdog_timer = QTimer(self)
        self.watchdog_timer.setInterval(30000)
        self.watchdog_timer.timeout.connect(self._run_watchdog_check)
        self.watchdog_timer.start()

    def _run_watchdog_check(self):
        """Silently audit RemotePC_Agent task status every 30s. Auto-restart if stopped or missing."""
        try:
            details = self.configurator.get_status_agent_details()
            installed = details.get("installed", False)
            running = details.get("running", False)
            if installed and not running:
                self.configurator.start_status_agent()
                # If currently viewing Status Agent or Checklist, refresh asynchronously
                current_widget = self.stack.currentWidget()
                if isinstance(current_widget, QScrollArea):
                    current_widget = current_widget.widget()
                if hasattr(current_widget, "refresh_status"):
                    current_widget.refresh_status()
        except Exception:
            pass

    def _init_tray(self):
        self.tray_mgr = SystemTrayManager(self.theme, self)
        self.tray_mgr.open_requested.connect(self._show_and_activate)
        self.tray_mgr.quit_requested.connect(self._quit_app)

    def _show_and_activate(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized | Qt.WindowActive)
        self.activateWindow()

    def _on_wizard_completed(self):
        self.nav_list.setCurrentRow(1)

    def _on_page_changed(self, index: int):
        # 1. Cleanly cancel pending background worker on outgoing page so switching never freezes UI
        old_widget = self.stack.currentWidget()
        if isinstance(old_widget, QScrollArea):
            old_widget = old_widget.widget()
        if hasattr(old_widget, "cancel_pending_worker"):
            old_widget.cancel_pending_worker()

        # 2. Switch page
        self.stack.setCurrentIndex(index)

        # 3. Refresh dynamic content on selection (unwrap QScrollArea if present)
        current_widget = self.stack.currentWidget()
        if isinstance(current_widget, QScrollArea):
            current_widget = current_widget.widget()
        if hasattr(current_widget, "refresh_status"):
            current_widget.refresh_status()
        elif hasattr(current_widget, "refresh_checklist"):
            current_widget.refresh_checklist()
        elif hasattr(current_widget, "refresh_settings"):
            current_widget.refresh_settings()

    def _toggle_theme(self):
        if self.theme.name == "light":
            self.apply_theme(DARK_THEME)
        else:
            self.apply_theme(LIGHT_THEME)

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.setStyleSheet(get_qss(theme))
        if hasattr(self, "btn_theme_toggle"):
            self.btn_theme_toggle.setText(f"Theme: {self.theme.name.capitalize()}")
        if hasattr(self, "lbl_logo"):
            self.lbl_logo.setPixmap(get_svg_pixmap("zap", color=self.theme.accent, size=18))
        if hasattr(self, "nav_items_def") and hasattr(self, "nav_list"):
            for i, (label, icon_name) in enumerate(self.nav_items_def):
                item = self.nav_list.item(i)
                if item:
                    item.setIcon(get_svg_icon(icon_name, color=self.theme.text_secondary, size=16))
        if hasattr(self, "pages"):
            for page in self.pages:
                if hasattr(page, "apply_theme"):
                    page.apply_theme(self.theme)

    def _relaunch_elevated(self):
        success = self.configurator.relaunch_elevated()
        if success:
            QApplication.quit()

    def _quit_app(self):
        self.force_quit = True
        if hasattr(self, "page_checklist") and hasattr(self.page_checklist, "_worker"):
            w = self.page_checklist._worker
            if w is not None and w.isRunning():
                w.quit()
                w.wait(1500)
        self.close()
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent):
        """Intercept window close to minimize to system tray instead of exiting."""
        if not self.force_quit:
            event.ignore()
            self.hide()
            self.tray_mgr.show_message("Remote PC Setup", "Application minimized to system tray.")
        else:
            event.accept()
