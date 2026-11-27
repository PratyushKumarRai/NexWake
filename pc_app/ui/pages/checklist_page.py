"""
Remote PC: Readiness Checklist Page (pc_app/ui/pages/checklist_page.py)
Displays the 8 readiness rows, MAC address copy button, individual Fix, Fix All, and Re-check.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QMessageBox, QApplication
)
from PySide6.QtCore import Qt, Signal, QThread
from typing import Optional

from pc_app.core.checklist_evaluator import ReadinessEvaluator, ChecklistItem
from pc_app.platforms.base import WakeConfigurator
from pc_app.ui.theme import ThemeColors
from pc_app.ui.icons import get_svg_icon, get_svg_pixmap

class ChecklistRow(QFrame):
    fix_requested = Signal(str)

    def __init__(self, item: ChecklistItem, theme: ThemeColors, is_admin: bool, parent=None):
        super().__init__(parent)
        self.item = item
        self.theme = theme
        self.is_admin = is_admin

        self.setObjectName("ChecklistRow")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        # Status Icon & Pill
        pill_bg, pill_fg, icon_name = self._get_status_styling(item.status)
        self.badge = QLabel(self)
        self.badge.setPixmap(get_svg_pixmap(icon_name, color=pill_fg, size=16))
        self.badge.setStyleSheet(f"""
            background-color: {pill_bg};
            border-radius: 4px;
            padding: 4px;
        """)
        self.badge.setFixedSize(26, 26)
        self.badge.setAlignment(Qt.AlignCenter)

        # Text labels
        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)

        self.lbl_title = QLabel(item.title, self)
        self.lbl_title.setStyleSheet("font-weight: 600; font-size: 13px;")

        self.lbl_status = QLabel(f"[{item.status_label}]", self)
        self.lbl_status.setStyleSheet(f"font-weight: 600; font-size: 11px; color: {pill_fg};")

        title_row.addWidget(self.lbl_title)
        title_row.addWidget(self.lbl_status)
        title_row.addStretch()

        self.lbl_expl = QLabel(item.explanation, self)
        self.lbl_expl.setStyleSheet(f"color: {theme.text_muted}; font-size: 12px;")
        self.lbl_expl.setWordWrap(True)

        info_layout.addLayout(title_row)
        info_layout.addWidget(self.lbl_expl)

        layout.addWidget(self.badge)
        layout.addLayout(info_layout, stretch=1)

        # Action Buttons Layout
        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(6)

        if item.extra_action_name and item.extra_action_label:
            self.btn_extra = QPushButton(item.extra_action_label, self)
            self.btn_extra.setProperty("class", "btn-secondary")
            self.btn_extra.setFixedHeight(30)
            self.btn_extra.clicked.connect(lambda: self.fix_requested.emit(item.extra_action_name))
            actions_layout.addWidget(self.btn_extra)

        if item.can_fix:
            btn_text = "Repair" if "agent" in item.id else "Fix"
            self.btn_fix = QPushButton(btn_text, self)
            self.btn_fix.setProperty("class", "btn-small")
            self.btn_fix.setFixedSize(65, 30)
            if not self.is_admin and "agent" not in item.id:
                self.btn_fix.setToolTip("Requires Administrator privileges.")
            self.btn_fix.clicked.connect(lambda: self.fix_requested.emit(item.fix_action_name))
            actions_layout.addWidget(self.btn_fix)
        elif not (item.extra_action_name and item.extra_action_label):
            spacer = QLabel("", self)
            spacer.setFixedWidth(65)
            actions_layout.addWidget(spacer)

        layout.addLayout(actions_layout)

    def _get_status_styling(self, status: str):
        if status == "green":
            return self.theme.badge_green_bg, self.theme.badge_green_fg, "check_circle"
        elif status == "red":
            return self.theme.badge_red_bg, self.theme.badge_red_fg, "alert_circle"
        elif status == "amber":
            return self.theme.badge_amber_bg, self.theme.badge_amber_fg, "alert_triangle"
        else:
            return self.theme.badge_grey_bg, self.theme.badge_grey_fg, "info"

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait(1500)
        super().closeEvent(event)

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        pill_bg, pill_fg, icon_name = self._get_status_styling(self.item.status)
        self.badge.setPixmap(get_svg_pixmap(icon_name, color=pill_fg, size=16))
        self.badge.setStyleSheet(f"""
            background-color: {pill_bg};
            border-radius: 4px;
            padding: 4px;
        """)
        self.lbl_status.setStyleSheet(f"font-weight: 600; font-size: 11px; color: {pill_fg};")
        self.lbl_expl.setStyleSheet(f"color: {theme.text_muted}; font-size: 12px;")

class ChecklistWorker(QThread):
    finished = Signal(object, object)

    def __init__(self, evaluator: ReadinessEvaluator, parent=None):
        super().__init__(parent)
        self.evaluator = evaluator

    def run(self):
        items, primary_adapter = self.evaluator.evaluate_all()
        self.finished.emit(items, primary_adapter)

class ReadinessChecklistPage(QWidget):
    def __init__(self, configurator: WakeConfigurator, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.configurator = configurator
        self.theme = theme
        self.evaluator = ReadinessEvaluator(configurator)
        self._worker: Optional[ChecklistWorker] = None

        self._init_ui()
        self.refresh_checklist()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(16)

        # Header Title (20px, weight 600)
        header_layout = QHBoxLayout()
        header_title = QLabel("Hardware & Power Readiness Checklist", self)
        header_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        header_layout.addWidget(header_title)
        header_layout.addStretch()

        self.btn_recheck = QPushButton("Re-check", self)
        self.btn_recheck.setIcon(get_svg_icon("refresh", color=self.theme.text_primary, size=16))
        self.btn_recheck.setMinimumWidth(100)
        self.btn_recheck.clicked.connect(self.refresh_checklist)
        header_layout.addWidget(self.btn_recheck)

        self.btn_fix_all = QPushButton("Fix All Issues", self)
        self.btn_fix_all.setProperty("class", "btn-primary")
        self.btn_fix_all.setIcon(get_svg_icon("zap", color=self.theme.accent_text, size=16))
        self.btn_fix_all.setMinimumWidth(130)
        self.btn_fix_all.clicked.connect(self._fix_all)
        header_layout.addWidget(self.btn_fix_all)

        main_layout.addLayout(header_layout)

        # MAC Address Banner Card
        self.mac_card = QFrame(self)
        self.mac_card.setObjectName("MacCard")
        mac_layout = QHBoxLayout(self.mac_card)
        mac_layout.setContentsMargins(16, 12, 16, 12)

        self.lbl_adapter_info = QLabel("Wired Network Adapter: Detecting...", self.mac_card)
        self.lbl_adapter_info.setWordWrap(True)
        self.lbl_adapter_info.setStyleSheet("font-weight: 500;")

        self.btn_copy_mac = QPushButton("Copy MAC", self.mac_card)
        self.btn_copy_mac.setProperty("class", "btn-small")
        self.btn_copy_mac.setIcon(get_svg_icon("copy", color=self.theme.text_primary, size=14))
        self.btn_copy_mac.clicked.connect(self._copy_mac)

        mac_layout.addWidget(self.lbl_adapter_info)
        mac_layout.addStretch()
        mac_layout.addWidget(self.btn_copy_mac)

        main_layout.addWidget(self.mac_card)

        # Checklist Rows Container
        self.rows_container = QVBoxLayout()
        self.rows_container.setSpacing(8)
        main_layout.addLayout(self.rows_container)
        main_layout.addStretch()

    def cancel_pending_worker(self):
        """Cleanly cancel any pending checklist background evaluation."""
        if self._worker is not None and self._worker.isRunning():
            try:
                self._worker.finished.disconnect(self._on_checklist_evaluated)
            except Exception:
                pass
            self._worker.quit()
            self._worker.wait(500)
            self._worker = None
            self.btn_recheck.setEnabled(True)
            self.btn_recheck.setText("Re-check")

    def refresh_checklist(self):
        if self._worker is not None and self._worker.isRunning():
            return

        self.btn_recheck.setEnabled(False)
        self.btn_recheck.setText("Checking...")

        self._worker = ChecklistWorker(self.evaluator, self)
        self._worker.finished.connect(self._on_checklist_evaluated)
        self._worker.start()

    def _on_checklist_evaluated(self, items, primary_adapter):
        self.btn_recheck.setEnabled(True)
        self.btn_recheck.setText("Re-check")

        # Clear existing rows safely
        while self.rows_container.count():
            child = self.rows_container.takeAt(0)
            w = child.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

        is_admin = self.configurator.is_admin()

        if primary_adapter:
            name = primary_adapter.get("Name", "Ethernet")
            desc = primary_adapter.get("InterfaceDescription", "Wired Controller")
            mac = primary_adapter.get("MacAddress", "Unknown")
            speed = primary_adapter.get("LinkSpeed", "100 Mbps")
            self.lbl_adapter_info.setText(f"Wired Adapter: {name} ({desc}) | MAC: {mac} | Speed: {speed}")
            self.current_mac = mac
            self.btn_copy_mac.setEnabled(bool(mac and mac != "Unknown"))
        else:
            self.lbl_adapter_info.setText("Wired Adapter: No physical wired adapter detected.")
            self.current_mac = ""
            self.btn_copy_mac.setEnabled(False)

        # Populate rows
        fixable_count = 0
        for it in items:
            if it.can_fix:
                fixable_count += 1
            row = ChecklistRow(it, self.theme, is_admin, self)
            row.fix_requested.connect(self._fix_single)
            self.rows_container.addWidget(row)

        self.btn_fix_all.setEnabled(fixable_count > 0 and is_admin)

    def _copy_mac(self):
        if getattr(self, "current_mac", None):
            QApplication.clipboard().setText(self.current_mac)
            QMessageBox.information(
                self,
                "MAC Address Copied",
                f"Wired MAC address '{self.current_mac}' copied to clipboard."
            )

    def _fix_single(self, action_name: str):
        if action_name == "start_status_agent":
            ok, msg = self.evaluator.fix_item(action_name)
            if ok:
                QMessageBox.information(self, "Agent Started", f"Success:\n{msg}")
            else:
                QMessageBox.warning(self, "Start Agent", f"Notice:\n{msg}")
            self.refresh_checklist()
            return

        if action_name == "fix_status_agent":
            ok, msg = self.evaluator.fix_item(action_name)
            if ok:
                QMessageBox.information(self, "Agent Repair", f"Status:\n{msg}")
            else:
                QMessageBox.warning(self, "Agent Repair", f"Status:\n{msg}")
            self.refresh_checklist()
            return

        if not self.configurator.is_admin():
            QMessageBox.warning(
                self,
                "Elevation Required",
                "What happened:\nModifying network adapter or power settings requires Administrator privileges.\n\n"
                "What to do next:\nClick 'Restart as Administrator' in the top banner."
            )
            return

        ok, msg = self.evaluator.fix_item(action_name)
        if ok:
            QMessageBox.information(self, "Setting Applied", f"Success:\n{msg}")
        else:
            QMessageBox.critical(self, "Action Failed", f"Error:\n{msg}")
        self.refresh_checklist()

    def _fix_all(self):
        if not self.configurator.is_admin():
            QMessageBox.warning(
                self,
                "Elevation Required",
                "What happened:\nModifying settings requires Administrator privileges.\n\n"
                "What to do next:\nClick 'Restart as Administrator' in the top banner."
            )
            return

        results = self.evaluator.fix_all()
        summary = "\n".join([f"{'✓' if ok else '✗'} {title}: {msg}" for title, ok, msg in results])
        QMessageBox.information(self, "Remediation Complete", f"Fix Results:\n\n{summary}")
        self.refresh_checklist()

    def closeEvent(self, event):
        if self._worker is not None and self._worker.isRunning():
            self._worker.quit()
            self._worker.wait(1500)
        super().closeEvent(event)

    def apply_theme(self, theme: ThemeColors):
        self.theme = theme
        self.btn_recheck.setIcon(get_svg_icon("refresh", color=theme.text_primary, size=16))
        self.btn_fix_all.setIcon(get_svg_icon("zap", color=theme.accent_text, size=16))
        self.btn_copy_mac.setIcon(get_svg_icon("copy", color=theme.text_primary, size=14))
        # Update existing rows in memory without re-running evaluate_all()
        for i in range(self.rows_container.count()):
            item = self.rows_container.itemAt(i)
            if item:
                w = item.widget()
                if isinstance(w, ChecklistRow):
                    w.apply_theme(theme)
