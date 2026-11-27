"""
Remote PC: Reusable Stat Card Component (laptop/ui/stat_card.py)
Displays a telemetry metric with title, large value, context subtitle, and vector icon.
"""

from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_pixmap

class StatCard(QFrame):
    def __init__(self, title: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.icon_name = icon_name

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        # Header row: Icon + Title
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(16, 16)

        self.title_label = QLabel(title, self)
        font_title = QFont()
        font_title.setPointSize(11)
        font_title.setBold(False)
        self.title_label.setFont(font_title)

        header_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()

        # Large Metric Value
        self.value_label = QLabel("--", self)
        font_val = QFont()
        font_val.setPointSize(20)
        font_val.setBold(True)
        self.value_label.setFont(font_val)

        # Subtitle / Context
        self.subtitle_label = QLabel("", self)
        font_sub = QFont()
        font_sub.setPointSize(10)
        self.subtitle_label.setFont(font_sub)

        layout.addLayout(header_layout)
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)

    def update_data(self, value: str, subtitle: str = "", theme: ThemeColors = None):
        self.value_label.setText(value)
        self.subtitle_label.setText(subtitle)
        if theme:
            pix = get_svg_pixmap(self.icon_name, color=theme.text_secondary, size=16)
            self.icon_label.setPixmap(pix)
            self.setStyleSheet(f"""
                QFrame#StatCard {{
                    background-color: {theme.window_bg};
                    border: 1px solid {theme.card_border};
                    border-radius: 8px;
                }}
            """)
            self.title_label.setStyleSheet(f"color: {theme.text_secondary}; background: transparent; border: none;")
            self.value_label.setStyleSheet(f"color: {theme.text_primary}; background: transparent; border: none;")
            self.subtitle_label.setStyleSheet(f"color: {theme.text_muted}; background: transparent; border: none;")
