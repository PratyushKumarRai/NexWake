"""
Remote PC: Reusable Status Pill Component (laptop/ui/status_pill.py)
Rounded status badge pairing vector icon, clear text label, and semantic colors.
Never relies on color alone.
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont

from laptop.ui.theme import ThemeColors
from laptop.ui.icons import get_svg_pixmap

class StatusPill(QWidget):
    def __init__(self, parent=None, is_large=False):
        super().__init__(parent)
        self.is_large = is_large
        self._current_style = "neutral"

        layout = QHBoxLayout(self)
        h_pad = 16 if is_large else 10
        v_pad = 6 if is_large else 3
        layout.setContentsMargins(h_pad, v_pad, h_pad, v_pad)
        layout.setSpacing(8 if is_large else 6)

        self.icon_label = QLabel(self)
        self.icon_size = 20 if is_large else 14
        self.icon_label.setFixedSize(self.icon_size, self.icon_size)

        self.text_label = QLabel(self)
        font = QFont()
        font.setPointSize(13 if is_large else 11)
        font.setBold(True)
        self.text_label.setFont(font)

        layout.addWidget(self.icon_label)
        layout.addWidget(self.text_label)

    def set_state(self, label: str, style: str, icon_name: str, theme: ThemeColors):
        """
        Update the pill's content and appearance.
        style: 'success', 'warning', 'danger', 'neutral'
        """
        self._current_style = style
        self.text_label.setText(label)

        # Style resolution
        if style == "success":
            bg = theme.success_bg
            border = theme.success_border
            fg = theme.success_text
        elif style == "warning":
            bg = theme.warning_bg
            border = theme.warning_border
            fg = theme.warning_text
        elif style == "danger":
            bg = theme.danger_bg
            border = theme.danger_border
            fg = theme.danger_text
        else:
            bg = theme.neutral_bg
            border = theme.neutral_border
            fg = theme.neutral_text

        # Update vector icon with matching foreground color
        pix = get_svg_pixmap(icon_name, color=fg, size=self.icon_size)
        self.icon_label.setPixmap(pix)
        self.text_label.setStyleSheet(f"color: {fg}; background: transparent;")

        radius = 16 if self.is_large else 12
        self.setStyleSheet(f"""
            StatusPill {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: {radius}px;
            }}
        """)
