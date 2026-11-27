"""
Remote PC: System Tray Integration (pc_app/ui/tray.py)
Manages the system tray icon, lifecycle (close-to-tray), status states, and context menu.
"""

from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from PySide6.QtGui import QIcon, QAction
from PySide6.QtCore import Signal, QObject

from pc_app.ui.icons import get_svg_icon
from pc_app.ui.theme import ThemeColors

class SystemTrayManager(QObject):
    open_requested = Signal()
    toggle_reporting_requested = Signal()
    quit_requested = Signal()

    def __init__(self, theme: ThemeColors, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.is_reporting = True

        self.tray_icon = QSystemTrayIcon(parent)
        self._init_menu()
        self.set_state("green", "NexWake Host: Active & Reporting")

        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _init_menu(self):
        self.menu = QMenu()

        self.act_open = QAction("Open NexWake Host", self.menu)
        self.act_open.setIcon(get_svg_icon("desktop", color=self.theme.accent, size=16))
        self.act_open.triggered.connect(self.open_requested.emit)

        self.act_pause = QAction("Pause Reporting", self.menu)
        self.act_pause.triggered.connect(self._toggle_reporting)

        self.act_quit = QAction("Quit NexWake Host", self.menu)
        self.act_quit.triggered.connect(self.quit_requested.emit)

        self.menu.addAction(self.act_open)
        self.menu.addAction(self.act_pause)
        self.menu.addSeparator()
        self.menu.addAction(self.act_quit)

        self.tray_icon.setContextMenu(self.menu)

    def _toggle_reporting(self):
        self.is_reporting = not self.is_reporting
        if self.is_reporting:
            self.act_pause.setText("Pause Reporting")
            self.set_state("green", "NexWake Host: Active & Reporting")
        else:
            self.act_pause.setText("Resume Reporting")
            self.set_state("amber", "NexWake Host: Reporting Paused")
        self.toggle_reporting_requested.emit()

    def set_state(self, state: str, tooltip: str):
        """Set tray icon status color: 'green', 'amber', or 'red'."""
        if state == "green":
            icon = get_svg_icon("check_circle", color="#10B981", size=22)
        elif state == "amber":
            icon = get_svg_icon("alert_triangle", color="#F59E0B", size=22)
        else:
            icon = get_svg_icon("alert_circle", color="#EF4444", size=22)

        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip(tooltip)

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_requested.emit()

    def show_message(self, title: str, message: str):
        self.tray_icon.showMessage(title, message, QSystemTrayIcon.Information, 3000)
