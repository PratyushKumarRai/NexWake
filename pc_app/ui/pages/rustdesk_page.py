"""
Remote PC: RustDesk Management Page (pc_app/ui/pages/rustdesk_page.py)
Detects RustDesk service, offers verified download, displays ID prominently,
and provides password rotation (shown ONCE on screen with Copy button).
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox, QApplication, QDialog, QLineEdit, QCheckBox
)
from PySide6.QtCore import Qt

from pc_app.core.rustdesk_manager import RustDeskManager
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap
from remotepc.core.design_system import FONT_FAMILY, FONT_MONO

class PasswordDisplayDialog(QDialog):
    """
    Shows the newly generated permanent password ONCE on screen with a Copy button.
    Security Rule: Never printed to logs, chat, files, or network payloads.
    """
    def __init__(self, password: str, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New RustDesk Password")
        self.setFixedSize(440, 240)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        lbl_title = QLabel("New Permanent Password Generated", self)
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            "This password has been applied directly to your local RustDesk service.\n"
            "Save it to your laptop now. It will NEVER be shown again and cannot be retrieved.",
            self
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet(f"color: {theme.text_secondary}; font-size: 12px;")
        layout.addWidget(lbl_desc)

        # Password display box with copy button
        box_layout = QHBoxLayout()
        box_layout.setSpacing(8)
        self.txt_pass = QLineEdit(password, self)
        self.txt_pass.setReadOnly(True)
        self.txt_pass.setStyleSheet(f"""
            font-size: 14px;
            font-family: {FONT_MONO};
            font-weight: 700;
            padding: 8px 12px;
            letter-spacing: 1px;
            background-color: {theme.bg_card};
            color: {theme.text_primary};
            border: 1px solid {theme.accent};
            border-radius: 6px;
        """)

        btn_copy = QPushButton("Copy", self)
        btn_copy.setProperty("class", "btn-primary")
        btn_copy.setFixedHeight(36)
        btn_copy.setIcon(get_svg_icon("copy", color=theme.accent_text, size=16))
        btn_copy.clicked.connect(self._copy_password)

        box_layout.addWidget(self.txt_pass)
        box_layout.addWidget(btn_copy)
        layout.addLayout(box_layout)

        layout.addStretch()

        btn_done = QPushButton("Done (Close Password View)", self)
        btn_done.setFixedHeight(32)
        btn_done.clicked.connect(self.accept)
        layout.addWidget(btn_done)

    def _copy_password(self):
        QApplication.clipboard().setText(self.txt_pass.text())
        QMessageBox.information(
            self,
            "Password Copied",
            "Permanent password copied to clipboard. Paste it into your laptop's password saver now."
        )

class RustDeskManagementPage(QWidget):
    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.manager = RustDeskManager()

        self._init_ui()
        self.refresh_status()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title (20px, weight 600)
        header_title = QLabel("RustDesk Unattended Remote Desktop", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        main_layout.addWidget(header_title)

        # Top Warning Banner (Left border 4px orange, bg-warning-soft, text warning color, with dismiss button)
        self.banner_warning = QFrame(self)
        self.banner_warning.setObjectName("BannerWarning")
        warn_layout = QHBoxLayout(self.banner_warning)
        warn_layout.setContentsMargins(12, 10, 12, 10)
        warn_layout.setSpacing(10)

        self.lbl_warn_icon = QLabel(self.banner_warning)
        self.lbl_warn_icon.setPixmap(get_svg_pixmap("alert_triangle", color=self.theme.badge_amber_fg, size=18))
        self.lbl_warn_text = QLabel("RustDesk service is stopped or not installed.", self.banner_warning)
        self.lbl_warn_text.setWordWrap(True)
        self.lbl_warn_text.setStyleSheet(f"color: {self.theme.badge_amber_fg}; font-weight: 600; font-size: 13px;")

        self.btn_dismiss_warn = QPushButton("✕", self.banner_warning)
        self.btn_dismiss_warn.setFixedSize(24, 24)
        self.btn_dismiss_warn.setStyleSheet(f"color: {self.theme.badge_amber_fg}; font-weight: 700; border: none; font-size: 14px;")
        self.btn_dismiss_warn.clicked.connect(self.banner_warning.hide)

        warn_layout.addWidget(self.lbl_warn_icon)
        warn_layout.addWidget(self.lbl_warn_text, stretch=1)
        warn_layout.addWidget(self.btn_dismiss_warn)
        main_layout.addWidget(self.banner_warning)
        self.banner_warning.hide()

        # Auto-Repair Notice Banner (shown if watchdog recently performed a repair)
        self.banner_repair = QFrame(self)
        self.banner_repair.setObjectName("BannerRepair")
        repair_layout = QHBoxLayout(self.banner_repair)
        repair_layout.setContentsMargins(12, 10, 12, 10)
        repair_layout.setSpacing(10)

        self.lbl_repair_icon = QLabel(self.banner_repair)
        self.lbl_repair_icon.setPixmap(get_svg_pixmap("alert_triangle", color=self.theme.badge_amber_fg, size=18))
        self.lbl_repair_text = QLabel("Watchdog repaired remote service", self.banner_repair)
        self.lbl_repair_text.setWordWrap(True)
        self.lbl_repair_text.setStyleSheet(f"color: {self.theme.badge_amber_fg}; font-weight: 600; font-size: 13px;")

        btn_dismiss_repair = QPushButton("Dismiss", self.banner_repair)
        btn_dismiss_repair.setProperty("class", "btn-small")
        btn_dismiss_repair.clicked.connect(self._dismiss_repair_notice)

        repair_layout.addWidget(self.lbl_repair_icon)
        repair_layout.addWidget(self.lbl_repair_text, stretch=1)
        repair_layout.addWidget(btn_dismiss_repair)
        main_layout.addWidget(self.banner_repair)
        self.banner_repair.hide()

        # 1. Status Card (Pill badge top-left, action buttons aligned right on same row, 10px radius, 16px padding)
        self.status_card = QFrame(self)
        self.status_card.setObjectName("StatusCard")
        status_layout = QVBoxLayout(self.status_card)
        status_layout.setContentsMargins(16, 16, 16, 16)
        status_layout.setSpacing(12)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        # Status Badge Pill (padding 3px 8px, border-radius 999px)
        self.badge_status = QLabel("Checking...", self.status_card)
        self.badge_status.setStyleSheet(f"""
            background-color: {self.theme.badge_grey_bg};
            color: {self.theme.badge_grey_fg};
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 12px;
            font-weight: 600;
        """)
        header_row.addWidget(self.badge_status)

        self.lbl_service_title = QLabel("RustDesk Remote Service", self.status_card)
        self.lbl_service_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        header_row.addWidget(self.lbl_service_title)

        header_row.addStretch()

        # Action buttons aligned right on same row (32px height, outlined style)
        self.btn_fix_service = QPushButton("Start Service", self.status_card)
        self.btn_fix_service.setFixedHeight(32)
        self.btn_fix_service.setIcon(get_svg_icon("check_circle", color=self.theme.text_primary, size=14))
        self.btn_fix_service.clicked.connect(self._fix_service)
        self.btn_fix_service.hide()
        header_row.addWidget(self.btn_fix_service)

        self.btn_download_top = QPushButton("Verify Binary", self.status_card)
        self.btn_download_top.setFixedHeight(32)
        self.btn_download_top.setIcon(get_svg_icon("download", color=self.theme.text_primary, size=14))
        self.btn_download_top.clicked.connect(self._download_rustdesk)
        header_row.addWidget(self.btn_download_top)

        status_layout.addLayout(header_row)

        self.lbl_service_desc = QLabel("Detecting RustDesk installation...", self.status_card)
        self.lbl_service_desc.setWordWrap(True)
        self.lbl_service_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        status_layout.addWidget(self.lbl_service_desc)

        main_layout.addWidget(self.status_card)

        # 2. RustDesk ID Card (Prominently displayed 28px Cascadia Code / monospace centered, Copy ID button below)
        self.id_card = QFrame(self)
        self.id_card.setObjectName("IDCard")
        id_layout = QVBoxLayout(self.id_card)
        id_layout.setContentsMargins(16, 16, 16, 16)
        id_layout.setSpacing(8)

        lbl_id_header = QLabel("Target RustDesk ID", self.id_card)
        lbl_id_header.setStyleSheet("font-size: 15px; font-weight: 600;")
        id_layout.addWidget(lbl_id_header)

        lbl_id_caption = QLabel(
            "This unique ID identifies your desktop PC. Paired laptops use it to establish secure, direct connections.",
            self.id_card
        )
        lbl_id_caption.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        id_layout.addWidget(lbl_id_caption)

        # Prominent 28px Monospace ID
        self.lbl_id_val = QLabel("--- --- ---", self.id_card)
        self.lbl_id_val.setAlignment(Qt.AlignCenter)
        self.lbl_id_val.setStyleSheet(f"""
            font-size: 28px;
            font-weight: 700;
            font-family: {FONT_MONO};
            color: {self.theme.accent};
            padding: 12px 0 6px 0;
            letter-spacing: 2px;
        """)
        id_layout.addWidget(self.lbl_id_val)

        # Centered "Copy ID" secondary button
        id_btn_row = QHBoxLayout()
        id_btn_row.addStretch()
        self.btn_copy_id = QPushButton("Copy ID", self.id_card)
        self.btn_copy_id.setFixedHeight(32)
        self.btn_copy_id.setFixedWidth(120)
        self.btn_copy_id.setIcon(get_svg_icon("copy", color=self.theme.text_primary, size=14))
        self.btn_copy_id.clicked.connect(self._copy_id)
        id_btn_row.addWidget(self.btn_copy_id)
        id_btn_row.addStretch()
        id_layout.addLayout(id_btn_row)

        main_layout.addWidget(self.id_card)

        # 3. Watchdog Setting Card
        watchdog_card = QFrame(self)
        watchdog_card.setObjectName("WatchdogCard")
        watchdog_layout = QVBoxLayout(watchdog_card)
        watchdog_layout.setContentsMargins(16, 16, 16, 16)
        watchdog_layout.setSpacing(8)

        lbl_watchdog_title = QLabel("Service Watchdog & Resilience", watchdog_card)
        lbl_watchdog_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        watchdog_layout.addWidget(lbl_watchdog_title)

        self.chk_keep_running = QCheckBox("Keep remote access service running (Recommended)", watchdog_card)
        self.chk_keep_running.setStyleSheet("font-weight: 600; font-size: 13px;")
        self.chk_keep_running.toggled.connect(self._on_watchdog_toggled)
        watchdog_layout.addWidget(self.chk_keep_running)

        lbl_watchdog_desc = QLabel(
            "When enabled, the background system agent monitors and ensures RustDesk is always "
            "running and ready for unattended connections. If you deliberately stop RustDesk from its "
            "system tray icon, this setting turns off to respect your choice until you re-enable it here.",
            watchdog_card
        )
        lbl_watchdog_desc.setWordWrap(True)
        lbl_watchdog_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        watchdog_layout.addWidget(lbl_watchdog_desc)

        main_layout.addWidget(watchdog_card)

        # 4. Password Management Card
        pwd_card = QFrame(self)
        pwd_card.setObjectName("PwdCard")
        pwd_layout = QVBoxLayout(pwd_card)
        pwd_layout.setContentsMargins(16, 16, 16, 16)
        pwd_layout.setSpacing(10)

        lbl_pwd_title = QLabel("Permanent Unattended Password (Auto-Sync)", pwd_card)
        lbl_pwd_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        pwd_layout.addWidget(lbl_pwd_title)

        self.lbl_pw_version = QLabel("Password Version: v1 (managed automatically)", pwd_card)
        self.lbl_pw_version.setStyleSheet(f"color: {self.theme.accent}; font-weight: 600; font-size: 13px;")
        pwd_layout.addWidget(self.lbl_pw_version)

        lbl_pwd_desc = QLabel(
            "Manage the unattended access password used to connect from your laptop. "
            "Passwords are deterministically derived using RFC 5869 HKDF from a secret pairing key. "
            "When rotated, your laptop automatically syncs the new password without sending any secrets over the network.",
            pwd_card
        )
        lbl_pwd_desc.setWordWrap(True)
        lbl_pwd_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        pwd_layout.addWidget(lbl_pwd_desc)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_rotate_pwd = QPushButton("Set New Password", pwd_card)
        self.btn_rotate_pwd.setProperty("class", "btn-primary")
        self.btn_rotate_pwd.setFixedHeight(36)
        self.btn_rotate_pwd.setIcon(get_svg_icon("key", color=self.theme.accent_text, size=16))
        self.btn_rotate_pwd.clicked.connect(self._rotate_password)

        self.btn_show_pwd = QPushButton("Show Password", pwd_card)
        self.btn_show_pwd.setFixedHeight(32)
        self.btn_show_pwd.setIcon(get_svg_icon("eye", color=self.theme.text_primary, size=16))
        self.btn_show_pwd.clicked.connect(self._show_password_dialog)

        self.btn_download = QPushButton("Download RustDesk", pwd_card)
        self.btn_download.setFixedHeight(32)
        self.btn_download.setIcon(get_svg_icon("download", color=self.theme.text_primary, size=14))
        self.btn_download.clicked.connect(self._download_rustdesk)

        btn_row.addWidget(self.btn_rotate_pwd)
        btn_row.addWidget(self.btn_show_pwd)
        btn_row.addWidget(self.btn_download)
        btn_row.addStretch()
        pwd_layout.addLayout(btn_row)

        main_layout.addWidget(pwd_card)

        # 5. Display Resolution & Automatic Rollback Card
        disp_card = QFrame(self)
        disp_card.setObjectName("DispCard")
        disp_layout = QVBoxLayout(disp_card)
        disp_layout.setContentsMargins(16, 16, 16, 16)
        disp_layout.setSpacing(10)

        lbl_disp_title = QLabel("Display Resolution & Automatic Rollback", disp_card)
        lbl_disp_title.setStyleSheet("font-size: 15px; font-weight: 600;")
        disp_layout.addWidget(lbl_disp_title)

        self.lbl_disp_mode = QLabel("Active Display: Detecting...", disp_card)
        self.lbl_disp_mode.setStyleSheet(f"color: {self.theme.accent}; font-weight: 600; font-size: 13px;")
        disp_layout.addWidget(self.lbl_disp_mode)

        lbl_disp_desc = QLabel(
            "When remote laptop matching is active, your PC dynamically matches the laptop's resolution during the session. "
            "If the session disconnects, the network drops, or the PC reboots, the display automatically restores to native 2560x1440 @ 180 Hz.",
            disp_card
        )
        lbl_disp_desc.setWordWrap(True)
        lbl_disp_desc.setStyleSheet(f"color: {self.theme.text_secondary}; font-size: 13px;")
        disp_layout.addWidget(lbl_disp_desc)

        disp_btn_row = QHBoxLayout()
        self.btn_restore_disp = QPushButton("Restore PC Display Now (2560x1440 @ 180Hz)", disp_card)
        self.btn_restore_disp.setFixedHeight(32)
        self.btn_restore_disp.setIcon(get_svg_icon("refresh_cw", color=self.theme.text_primary, size=16))
        self.btn_restore_disp.setToolTip("Immediately resets your monitor to its native 2560x1440 resolution and 180 Hz refresh rate if an interrupted remote session left it altered.")
        self.btn_restore_disp.clicked.connect(self._restore_display_now)

        disp_btn_row.addWidget(self.btn_restore_disp)
        disp_btn_row.addStretch()
        disp_layout.addLayout(disp_btn_row)

        main_layout.addWidget(disp_card)
        main_layout.addStretch()

    def refresh_status(self):
        exe_path = self.manager.find_executable()
        rd_id = self.manager.get_id()
        is_svc = self.manager.is_service_installed()

        if exe_path and is_svc:
            self.badge_status.setText("Service: Active")
            self.badge_status.setStyleSheet(f"""
                background-color: {self.theme.badge_green_bg};
                color: {self.theme.badge_green_fg};
                padding: 4px 10px;
                border-radius: 999px;
                font-size: 12px;
                font-weight: 600;
            """)
            self.lbl_service_title.setText("RustDesk Remote Service: Active & Running")
            self.lbl_service_desc.setText(f"Executable: {exe_path} (Runs automatically as LocalSystem Windows service)")
            self.btn_download.setText("Re-verify RustDesk Binary")
            self.btn_download_top.setText("Re-verify Binary")
            self.btn_fix_service.hide()
            self.banner_warning.hide()
        elif exe_path:
            self.badge_status.setText("Service: Stopped")
            self.badge_status.setStyleSheet(f"""
                background-color: {self.theme.badge_amber_bg};
                color: {self.theme.badge_amber_fg};
                padding: 4px 10px;
                border-radius: 999px;
                font-size: 12px;
                font-weight: 600;
            """)
            self.lbl_service_title.setText("RustDesk Remote Service: Stopped")
            self.lbl_service_desc.setText("RustDesk service must be running for unattended remote access before user sign-in.")
            self.btn_fix_service.setText("Start Service")
            self.btn_fix_service.show()
            self.lbl_warn_text.setText("RustDesk service is installed but currently stopped. Unattended access requires the service.")
            self.banner_warning.show()
        else:
            self.badge_status.setText("Not Installed")
            self.badge_status.setStyleSheet(f"""
                background-color: {self.theme.badge_red_bg};
                color: {self.theme.badge_red_fg};
                padding: 4px 10px;
                border-radius: 999px;
                font-size: 12px;
                font-weight: 600;
            """)
            self.lbl_service_title.setText("RustDesk: Not Found")
            self.lbl_service_desc.setText("RustDesk is required to enable unattended remote desktop sessions.")
            self.btn_fix_service.hide()
            self.lbl_warn_text.setText("RustDesk is not installed on this PC. Click 'Download Verified RustDesk' below.")
            self.banner_warning.show()

        if rd_id and rd_id != "unknown":
            self.lbl_id_val.setText(rd_id)
            self.btn_copy_id.setEnabled(True)
        else:
            self.lbl_id_val.setText("Not Available (Service Stopped)")
            self.btn_copy_id.setEnabled(False)

        current_v = self.manager.get_pw_version()
        self.lbl_pw_version.setText(f"Password Version: v{current_v} (managed automatically)")

        # Refresh watchdog toggle state
        self.chk_keep_running.blockSignals(True)
        self.chk_keep_running.setChecked(self.manager.get_watchdog_setting())
        self.chk_keep_running.blockSignals(False)

        # Check for unacknowledged auto-repair notices
        notice = self.manager.get_repair_notice()
        if notice:
            ts = notice.get("timestamp", "Recently")
            action = notice.get("action", "Repaired service")
            detail = notice.get("detail", "")
            self.lbl_repair_text.setText(f"Watchdog Notice ({ts}): {action} - {detail}")
            self.banner_repair.show()
        else:
            self.banner_repair.hide()

        # Update display status
        try:
            from remotepc.core.display_manager import query_active_display_mode
            cur = query_active_display_mode() or {}
            w = cur.get("width", 2560)
            h = cur.get("height", 1440)
            f = cur.get("refresh_rate_hz", 180)
            status_text = f"Active Display: {w}x{h} @ {f}Hz | Native Profile: 2560x1440 @ 180Hz"
            if w == 2560 and h == 1440 and f >= 180:
                status_text += " (Optimal)"
            else:
                status_text += " (Session Active or Altered)"
            self.lbl_disp_mode.setText(status_text)
        except Exception:
            pass

    def _restore_display_now(self):
        try:
            from remotepc.core.display_manager import restore_native_display
            ok, msg, mode = restore_native_display(persistent=False)
            if ok:
                QMessageBox.information(self, "Display Restored", f"Success:\n{msg}")
            else:
                QMessageBox.warning(self, "Display Restore Failed", f"Warning:\n{msg}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed restoring display: {e}")
        self.refresh_status()

    def _on_watchdog_toggled(self, checked: bool):
        self.manager.set_watchdog_setting(checked)
        if not checked:
            QMessageBox.information(
                self,
                "Watchdog Paused",
                "Automatic RustDesk service monitoring has been turned off.\n\n"
                "The background agent will no longer automatically restart or modify the RustDesk service "
                "until you re-enable this setting."
            )
        else:
            self.refresh_status()

    def _dismiss_repair_notice(self):
        self.manager.dismiss_repair_notice()
        self.banner_repair.hide()

    def _fix_service(self):
        ok, msg = self.manager.install_and_start_service()
        if ok:
            QMessageBox.information(self, "Service Status", msg)
        else:
            QMessageBox.warning(self, "Service Status", msg)
        self.refresh_status()

    def _copy_id(self):
        val = self.lbl_id_val.text()
        if val and not val.startswith("Not"):
            clean_val = val.replace(" ", "")
            QApplication.clipboard().setText(clean_val)
            QMessageBox.information(self, "Copied", f"RustDesk ID '{clean_val}' copied to clipboard.")

    def _download_rustdesk(self):
        confirm = QMessageBox.question(
            self,
            "Download RustDesk",
            "What will happen:\n"
            "This will download the official RustDesk installer from GitHub and verify both its SHA-256 hash "
            "and digital Authenticode signature before anything is saved.\n\n"
            "Do you want to proceed with the download?",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            ok, msg, path = self.manager.download_and_verify()
            if ok:
                QMessageBox.information(
                    self,
                    "RustDesk Verified",
                    f"Success:\n{msg}\n\nLocation: {path}\n\nInstall the downloaded service to complete setup."
                )
            else:
                QMessageBox.critical(self, "Verification Failed", f"Error:\n{msg}")
            self.refresh_status()

    def _rotate_password(self):
        current_v = self.manager.get_pw_version()
        next_v = current_v + 1
        confirm = QMessageBox.question(
            self,
            "Rotate Permanent Password",
            f"What will happen:\n"
            f"The unattended RustDesk password will be rotated from v{current_v} to v{next_v}.\n\n"
            f"The new password is deterministically derived using RFC 5869 HKDF and applied directly "
            f"to the local RustDesk service.\n\n"
            f"Your paired laptop will detect v{next_v} and automatically update its credentials without "
            f"transmitting any password over the network.\n\n"
            f"Do you want to rotate to version v{next_v} now?",
            QMessageBox.Yes | QMessageBox.No
        )
        if confirm == QMessageBox.Yes:
            ok, msg, new_pwd, new_version = self.manager.rotate_password()
            if ok:
                QMessageBox.information(
                    self,
                    "Password Rotated",
                    f"Success:\n"
                    f"RustDesk permanent password rotated to version v{new_version}.\n\n"
                    f"Your paired laptop will sync automatically on its next status check.\n"
                    f"The password is kept confidential and not shown by default."
                )
                self.refresh_status()
            else:
                QMessageBox.critical(self, "Password Rotation Failed", f"Error:\n{msg}")

    def _show_password_dialog(self):
        """Explicitly display the derived password on screen for manual entry on other devices."""
        pwd, version = self.manager.get_current_password()
        if not pwd:
            QMessageBox.warning(self, "Password Unavailable", "Could not derive password. Ensure pairing info exists.")
            return
        dlg = PasswordDisplayDialog(pwd, self.theme, self)
        dlg.exec()

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_copy_id.setIcon(get_svg_icon("copy", color=theme.text_primary, size=14))
        self.btn_rotate_pwd.setIcon(get_svg_icon("key", color=theme.accent_text, size=16))
        self.btn_show_pwd.setIcon(get_svg_icon("eye", color=theme.text_primary, size=16))
        self.btn_download.setIcon(get_svg_icon("download", color=theme.text_primary, size=14))
        self.btn_download_top.setIcon(get_svg_icon("download", color=theme.text_primary, size=14))
        self.btn_restore_disp.setIcon(get_svg_icon("refresh_cw", color=theme.text_primary, size=16))
        # Update badge styling in memory without running external processes
        current_badge = self.badge_status.text()
        if "Active" in current_badge:
            bg, fg = self.theme.badge_green_bg, self.theme.badge_green_fg
        elif "Stopped" in current_badge:
            bg, fg = self.theme.badge_amber_bg, self.theme.badge_amber_fg
        else:
            bg, fg = self.theme.badge_red_bg, self.theme.badge_red_fg
        self.badge_status.setStyleSheet(f"""
            background-color: {bg};
            color: {fg};
            padding: 4px 10px;
            border-radius: 999px;
            font-size: 12px;
            font-weight: 600;
        """)
