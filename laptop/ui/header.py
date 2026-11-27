"""
Remote PC: Header Component (laptop/ui/header.py)
Displays PC name, hardware description, and the primary large status pill.
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from remotepc.core.models import SystemStateResult
from laptop.ui.theme import ThemeColors
from laptop.ui.status_pill import StatusPill

class HeaderWidget(QWidget):
    def __init__(self, pc_name: str = "Host PC", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # Left: Titles
        titles_layout = QVBoxLayout()
        titles_layout.setContentsMargins(0, 0, 0, 0)
        titles_layout.setSpacing(4)

        self.name_label = QLabel(pc_name, self)
        font_name = QFont()
        font_name.setPointSize(20)
        font_name.setBold(True)
        self.name_label.setFont(font_name)

        self.subtitle_label = QLabel("Mercury H81 · Realtek PCIe FE · Remote PC", self)
        font_sub = QFont()
        font_sub.setPointSize(11)
        self.subtitle_label.setFont(font_sub)

        titles_layout.addWidget(self.name_label)
        titles_layout.addWidget(self.subtitle_label)

        # Right: Large Status Pill
        self.pill = StatusPill(self, is_large=True)

        layout.addLayout(titles_layout)
        layout.addStretch()
        layout.addWidget(self.pill, alignment=Qt.AlignVCenter)

    def set_pc_name(self, name: str):
        self.name_label.setText(name)

    def update_state(self, result: SystemStateResult, theme: ThemeColors):
        self.name_label.setStyleSheet(f"color: {theme.text_primary};")
        self.subtitle_label.setStyleSheet(f"color: {theme.text_muted};")
        self.pill.set_state(
            label=result.pill_label,
            style=result.pill_style,
            icon_name=result.icon_name,
            theme=theme
        )
