"""
Remote PC: App & Power Settings Page (pc_app/ui/pages/settings_page.py)
Allows configuration of system settings, two-tier idle auto-shutdown timeouts,
and network parameters:
- System Settings: Service watchdog & resilience
- Idle Shutdown: Tier 1 warning and Tier 2 forced shutdown
- Network: Wake-on-LAN broadcast mode & Broker TLS
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QComboBox, QCheckBox, QMessageBox, QGridLayout
)
from PySide6.QtCore import Qt

from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon
from pc_agent.idle_guard import (
    get_idle_warn_minutes,
    get_idle_shutdown_hours,
    set_idle_settings
)
from pc_app.core.rustdesk_manager import RustDeskManager

class SettingsPage(QWidget):
    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.rd_manager = RustDeskManager()

        self._init_ui()
        self.refresh_settings()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title (20px, weight 600)
        header_title = QLabel("System & Power Settings", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        main_layout.addWidget(header_title)

        # 1. System Settings Card
        sys_card = QFrame(self)
        sys_card.setObjectName("SysSettingsCard")
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(16, 16, 16, 16)
        sys_layout.setSpacing(12)

        lbl_sys_title = QLabel("System Settings", sys_card)
        lbl_sys_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        sys_layout.addWidget(lbl_sys_title)

        lbl_sys_desc = QLabel(
            "Configure background monitoring and resilience for unattended remote access.",
            sys_card
        )
        lbl_sys_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        sys_layout.addWidget(lbl_sys_desc)

        sys_grid = QGridLayout()
        sys_grid.setHorizontalSpacing(16)
        sys_grid.setVerticalSpacing(12)

        lbl_watchdog = QLabel("Remote service watchdog:", sys_card)
        lbl_watchdog.setStyleSheet("font-size: 13px; font-weight: 500;")
        self.chk_watchdog = QCheckBox("Keep service running automatically", sys_card)
        self.chk_watchdog.setStyleSheet("font-weight: 500; font-size: 13px;")
        self.chk_watchdog.toggled.connect(self._on_watchdog_toggled)
        sys_grid.addWidget(lbl_watchdog, 0, 0)
        sys_grid.addWidget(self.chk_watchdog, 0, 1)

        lbl_startup = QLabel("Windows startup mode:", sys_card)
        lbl_startup.setStyleSheet("font-size: 13px; font-weight: 500;")
        lbl_startup_val = QLabel("Session 0 Boot-Time Task", sys_card)
        lbl_startup_val.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {self.theme.accent};")
        sys_grid.addWidget(lbl_startup, 1, 0)
        sys_grid.addWidget(lbl_startup_val, 1, 1)

        sys_layout.addLayout(sys_grid)
        main_layout.addWidget(sys_card)

        # 2. Idle Shutdown Card
        idle_card = QFrame(self)
        idle_card.setObjectName("IdleShutdownCard")
        idle_layout = QVBoxLayout(idle_card)
        idle_layout.setContentsMargins(16, 16, 16, 16)
        idle_layout.setSpacing(12)

        lbl_idle_title = QLabel("Idle Shutdown", idle_card)
        lbl_idle_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        idle_layout.addWidget(lbl_idle_title)

        lbl_idle_desc = QLabel(
            "Two-tier idle management protects against forgotten sessions while conserving energy.\n"
            "Tier 1 issues a dismissible warning to your laptop. Tier 2 performs a clean power-off if still inactive.",
            idle_card
        )
        lbl_idle_desc.setWordWrap(True)
        lbl_idle_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        idle_layout.addWidget(lbl_idle_desc)

        idle_grid = QGridLayout()
        idle_grid.setHorizontalSpacing(16)
        idle_grid.setVerticalSpacing(12)

        # Setting 1: Idle Warning (Tier 1)
        lbl_warn = QLabel("Idle warning after:", idle_card)
        lbl_warn.setStyleSheet("font-size: 13px; font-weight: 500;")
        self.combo_warn = QComboBox(idle_card)
        self.combo_warn.setFixedWidth(200)
        self.combo_warn.addItem("Disabled", 0)
        self.combo_warn.addItem("15m", 15)
        self.combo_warn.addItem("30m", 30)
        self.combo_warn.addItem("45m", 45)
        self.combo_warn.addItem("60m", 60)
        self.combo_warn.currentIndexChanged.connect(lambda: self.lbl_saved_status.setText(""))
        idle_grid.addWidget(lbl_warn, 0, 0)
        idle_grid.addWidget(self.combo_warn, 0, 1)

        # Setting 2: Force Shutdown (Tier 2)
        lbl_shutdown = QLabel("Force shutdown after:", idle_card)
        lbl_shutdown.setStyleSheet("font-size: 13px; font-weight: 500;")
        self.combo_shutdown = QComboBox(idle_card)
        self.combo_shutdown.setFixedWidth(200)
        self.combo_shutdown.addItem("Disabled", 0)
        self.combo_shutdown.addItem("2h", 2)
        self.combo_shutdown.addItem("4h", 4)
        self.combo_shutdown.addItem("6h", 6)
        self.combo_shutdown.addItem("12h", 12)
        self.combo_shutdown.addItem("24h", 24)
        self.combo_shutdown.currentIndexChanged.connect(lambda: self.lbl_saved_status.setText(""))
        idle_grid.addWidget(lbl_shutdown, 1, 0)
        idle_grid.addWidget(self.combo_shutdown, 1, 1)

        idle_layout.addLayout(idle_grid)

        # Save Button: accent filled, right-aligned, 36px height
        save_row = QHBoxLayout()
        self.lbl_saved_status = QLabel("", idle_card)
        self.lbl_saved_status.setStyleSheet(f"color: {self.theme.badge_green_fg}; font-weight: 600; font-size: 12px;")
        save_row.addWidget(self.lbl_saved_status)
        save_row.addStretch()

        self.btn_save_power = QPushButton("Save Settings", idle_card)
        self.btn_save_power.setProperty("class", "btn-primary")
        self.btn_save_power.setFixedHeight(36)
        self.btn_save_power.setIcon(get_svg_icon("check_circle", color=self.theme.accent_text, size=16))
        self.btn_save_power.clicked.connect(self._save_power_settings)
        save_row.addWidget(self.btn_save_power)

        idle_layout.addLayout(save_row)
        main_layout.addWidget(idle_card)

        # 3. Network Card
        net_card = QFrame(self)
        net_card.setObjectName("NetSettingsCard")
        net_layout = QVBoxLayout(net_card)
        net_layout.setContentsMargins(16, 16, 16, 16)
        net_layout.setSpacing(12)

        lbl_net_title = QLabel("Network", net_card)
        lbl_net_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        net_layout.addWidget(lbl_net_title)

        lbl_net_desc = QLabel(
            "Wake-on-LAN broadcast routing and secure MQTT telemetry transport parameters.",
            net_card
        )
        lbl_net_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        net_layout.addWidget(lbl_net_desc)

        net_grid = QGridLayout()
        net_grid.setHorizontalSpacing(16)
        net_grid.setVerticalSpacing(12)

        lbl_wol = QLabel("Wake-on-LAN broadcast:", net_card)
        lbl_wol.setStyleSheet("font-size: 13px; font-weight: 500;")
        self.combo_wol = QComboBox(net_card)
        self.combo_wol.setFixedWidth(260)
        self.combo_wol.addItem("Subnet Dynamic Broadcast (UDP 9)")
        self.combo_wol.addItem("Global Broadcast (255.255.255.255)")
        net_grid.addWidget(lbl_wol, 0, 0)
        net_grid.addWidget(self.combo_wol, 0, 1)

        lbl_tls = QLabel("Telemetry transport security:", net_card)
        lbl_tls.setStyleSheet("font-size: 13px; font-weight: 500;")
        self.combo_tls = QComboBox(net_card)
        self.combo_tls.setFixedWidth(260)
        self.combo_tls.addItem("TLS 1.3 / Port 8883 (Encrypted)")
        self.combo_tls.addItem("Plain / Port 1883 (Unencrypted)")
        net_grid.addWidget(lbl_tls, 1, 0)
        net_grid.addWidget(self.combo_tls, 1, 1)

        net_layout.addLayout(net_grid)
        main_layout.addWidget(net_card)

        main_layout.addStretch()

    def refresh_settings(self):
        # Refresh Tier 1 Warning combo
        warn_mins = get_idle_warn_minutes(30)
        idx_warn = self.combo_warn.findData(warn_mins)
        if idx_warn != -1:
            self.combo_warn.setCurrentIndex(idx_warn)
        else:
            self.combo_warn.addItem(f"{warn_mins}m", warn_mins)
            self.combo_warn.setCurrentIndex(self.combo_warn.count() - 1)

        # Refresh Tier 2 Shutdown combo
        shut_hours = get_idle_shutdown_hours(6)
        idx_shut = self.combo_shutdown.findData(shut_hours)
        if idx_shut != -1:
            self.combo_shutdown.setCurrentIndex(idx_shut)
        else:
            self.combo_shutdown.addItem(f"{shut_hours}h", shut_hours)
            self.combo_shutdown.setCurrentIndex(self.combo_shutdown.count() - 1)

        # Refresh Watchdog
        self.chk_watchdog.setChecked(self.rd_manager.get_watchdog_setting())

    def _save_power_settings(self):
        warn_val = int(self.combo_warn.currentData() or 0)
        shut_val = int(self.combo_shutdown.currentData() or 0)

        ok = set_idle_settings(warn_minutes=warn_val, shutdown_hours=shut_val)
        if ok:
            msg_parts = []
            if warn_val > 0:
                msg_parts.append(f"Warning: {warn_val}m")
            else:
                msg_parts.append("Warning: Disabled")

            if shut_val > 0:
                msg_parts.append(f"Shutdown: {shut_val}h")
            else:
                msg_parts.append("Shutdown: Disabled")

            self.lbl_saved_status.setText(f"✓ Settings saved ({', '.join(msg_parts)})")
        else:
            QMessageBox.warning(self, "Save Error", "Failed to write configuration file.")

    def _on_watchdog_toggled(self, checked: bool):
        self.rd_manager.set_watchdog_setting(checked)

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_save_power.setIcon(get_svg_icon("check_circle", color=theme.accent_text, size=16))
