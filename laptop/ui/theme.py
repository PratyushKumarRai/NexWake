"""
Remote PC: UI Theme & Stylesheet Provider (laptop/ui/theme.py)
Generates high-DPI QSS styles with light and dark palette tokens following system settings
and unified under the shared Remote PC Design System.
"""

from dataclasses import dataclass
from typing import Dict, Any

from remotepc.core.design_system import (
    BG_PRIMARY_LIGHT, BG_PRIMARY_DARK,
    BG_CARD_LIGHT, BG_CARD_DARK,
    BG_SIDEBAR_LIGHT, BG_SIDEBAR_DARK,
    ACCENT, ACCENT_HOVER, ACCENT_TEXT,
    ACCENT_SOFT_LIGHT, ACCENT_SOFT_DARK,
    TEXT_PRIMARY_LIGHT, TEXT_PRIMARY_DARK,
    TEXT_SECONDARY_LIGHT, TEXT_SECONDARY_DARK,
    TEXT_MUTED_LIGHT, TEXT_MUTED_DARK,
    SUCCESS, SUCCESS_BG,
    WARNING, WARNING_BG,
    DANGER, DANGER_BG,
    BORDER_LIGHT, BORDER_DARK,
    CARD_RADIUS, SIDEBAR_WIDTH,
    FONT_FAMILY, FONT_MONO
)

@dataclass
class ThemeColors:
    name: str
    window_bg: str
    sidebar_bg: str
    card_bg: str
    card_border: str
    card_hover: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_soft: str
    accent_hover: str
    accent_text: str
    success_bg: str
    success_border: str
    success_text: str
    warning_bg: str
    warning_border: str
    warning_text: str
    danger_bg: str
    danger_border: str
    danger_text: str
    neutral_bg: str
    neutral_border: str
    neutral_text: str
    sidebar_width: int = SIDEBAR_WIDTH
    card_radius: int = CARD_RADIUS

    @property
    def bg_window(self) -> str:
        return self.window_bg

    @property
    def badge_amber_bg(self) -> str:
        return self.warning_bg

    @property
    def badge_amber_fg(self) -> str:
        return self.warning_text

    @property
    def card_title(self) -> str:
        return self.text_primary

    @property
    def card_text(self) -> str:
        return self.text_secondary

    @property
    def border(self) -> str:
        return self.card_border

    @property
    def badge_green_bg(self) -> str:
        return self.success_bg

    @property
    def badge_green_fg(self) -> str:
        return self.success_text

    @property
    def badge_red_bg(self) -> str:
        return self.danger_bg

    @property
    def badge_red_fg(self) -> str:
        return self.danger_text

    @property
    def badge_grey_bg(self) -> str:
        return self.neutral_bg

    @property
    def badge_grey_fg(self) -> str:
        return self.neutral_text

LIGHT_THEME = ThemeColors(
    name="light",
    window_bg=BG_PRIMARY_LIGHT,       # #F8F9FA
    sidebar_bg=BG_SIDEBAR_LIGHT,     # #F0F2F5
    card_bg=BG_CARD_LIGHT,           # #FFFFFF
    card_border=BORDER_LIGHT,        # #E5E7EB
    card_hover="#F3F4F6",
    text_primary=TEXT_PRIMARY_LIGHT, # #111827
    text_secondary=TEXT_SECONDARY_LIGHT, # #6B7280
    text_muted=TEXT_MUTED_LIGHT,     # #9CA3AF
    accent=ACCENT,                   # #2563EB
    accent_soft=ACCENT_SOFT_LIGHT,   # #EFF6FF
    accent_hover=ACCENT_HOVER,       # #1D4ED8
    accent_text=ACCENT_TEXT,         # #FFFFFF
    success_bg=SUCCESS_BG,           # #DCFCE7
    success_border="#BBF7D0",
    success_text=SUCCESS,            # #16A34A
    warning_bg=WARNING_BG,           # #FEF3C7
    warning_border="#FDE68A",
    warning_text=WARNING,            # #D97706
    danger_bg=DANGER_BG,             # #FEE2E2
    danger_border="#FECACA",
    danger_text=DANGER,              # #DC2626
    neutral_bg="#F3F4F6",
    neutral_border=BORDER_LIGHT,     # #E5E7EB
    neutral_text=TEXT_SECONDARY_LIGHT
)

DARK_THEME = ThemeColors(
    name="dark",
    window_bg="#1A1D23",              # bg_primary: #1A1D23
    sidebar_bg="#161920",             # bg_sidebar: #161920
    card_bg="#242830",                # bg_card: #242830
    card_border="#2D3340",            # border: #2D3340
    card_hover="#2D3340",
    text_primary="#F1F5F9",           # text_primary: #F1F5F9
    text_secondary="#94A3B8",         # text_secondary: #94A3B8
    text_muted="#64748B",
    accent="#3B82F6",                 # accent: #3B82F6
    accent_soft="#1E3A5F",
    accent_hover="#2563EB",
    accent_text="#FFFFFF",
    success_bg="#14532D",             # success_bg: #14532D
    success_border="#166534",
    success_text="#4ADE80",           # success_text: #4ADE80
    warning_bg="#451A03",             # warning_bg: #451A03
    warning_border="#92400E",
    warning_text="#FCD34D",           # warning_text: #FCD34D
    danger_bg="#450A0A",              # danger_bg: #450A0A
    danger_border="#991B1B",
    danger_text="#FCA5A5",            # danger_text: #FCA5A5
    neutral_bg="#242830",
    neutral_border="#2D3340",
    neutral_text="#94A3B8"
)

def get_theme(mode: str = "system") -> ThemeColors:
    if mode == "dark":
        return DARK_THEME
    elif mode == "light":
        return LIGHT_THEME
    # Auto system detection
    try:
        from remotepc.platform import get_platform
        is_dark = get_platform().is_dark_theme()
        return DARK_THEME if is_dark else LIGHT_THEME
    except Exception:
        return LIGHT_THEME

def generate_stylesheet(theme: ThemeColors, font_family: str = "Segoe UI") -> str:
    return f"""
    QMainWindow, QDialog, QWidget#centralWidget, QScrollArea, #DashboardScrollArea, #DashboardPage, QScrollArea > QWidget > QWidget {{
        background-color: {theme.window_bg};
        font-family: {FONT_FAMILY};
        color: {theme.text_primary};
    }}

    QLabel {{
        background-color: transparent;
        border: none;
        color: {theme.text_primary};
        font-size: 13px;
    }}

    /* Sidebar Navigation (220px fixed width, bg-sidebar) */
    #Sidebar {{
        background-color: {theme.sidebar_bg};
        border-right: 1px solid {theme.card_border};
        min-width: {theme.sidebar_width}px;
        max-width: {theme.sidebar_width}px;
    }}

    QListWidget#NavList {{
        background-color: transparent;
        border: none;
        outline: none;
        padding-top: 8px;
    }}

    QListWidget#NavList::item {{
        height: 36px;
        padding-left: 12px;
        margin: 2px 8px;
        border-radius: 6px;
        font-weight: 500;
        font-size: 13px;
        color: {theme.text_primary};
        border-left: 3px solid transparent;
    }}

    QListWidget#NavList::item:hover {{
        background-color: {theme.card_border};
        color: {theme.text_primary};
    }}

    QListWidget#NavList::item:selected {{
        background-color: {theme.accent_soft};
        color: {theme.accent};
        border-left: 3px solid {theme.accent};
        border-top-left-radius: 0px;
        border-bottom-left-radius: 0px;
        border-top-right-radius: 6px;
        border-bottom-right-radius: 6px;
        font-weight: 600;
    }}

    /* Cards (10px radius, 1px border, 16px internal padding) */
    QFrame.card, .card, QFrame[card="true"],
    #PCStatusCard, #ESP32StatusCard, #DisplayModeCard, #LogsCard {{
        background-color: {theme.card_bg};
        border: 1px solid {theme.card_border};
        border-radius: {theme.card_radius}px;
        padding: 16px;
    }}

    /* Primary Action Buttons */
    QPushButton.btn-primary {{
        background-color: {theme.accent};
        color: {theme.accent_text};
        font-size: 14px;
        font-weight: 600;
        min-height: 40px;
        border-radius: 8px;
        padding: 8px 20px;
        border: none;
    }}
    QPushButton.btn-primary:hover {{
        background-color: {theme.accent_hover};
    }}
    QPushButton.btn-primary:disabled {{
        background-color: {theme.neutral_bg};
        color: {theme.text_muted};
        border: 1px solid {theme.card_border};
    }}

    /* Cancel / Warning Action */
    QPushButton.btn-danger {{
        background-color: {theme.danger_bg};
        color: {theme.danger_text};
        border: 1px solid {theme.danger_border};
        font-size: 14px;
        font-weight: 600;
        min-height: 40px;
        border-radius: 8px;
        padding: 8px 20px;
    }}
    QPushButton.btn-danger:hover {{
        background-color: {theme.danger_border};
    }}

    /* Secondary / Icon Buttons */
    QPushButton.btn-secondary {{
        background-color: {theme.card_bg};
        color: {theme.text_primary};
        border: 1px solid {theme.card_border};
        font-size: 13px;
        font-weight: 500;
        border-radius: 6px;
        padding: 6px 14px;
        min-height: 32px;
    }}
    QPushButton.btn-secondary:hover {{
        background-color: {theme.card_hover};
    }}

    QPushButton.btn-small {{
        background-color: {theme.card_bg};
        border: 1px solid {theme.card_border};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        color: {theme.text_primary};
        font-weight: 500;
    }}
    QPushButton.btn-small:hover {{
        background-color: {theme.card_border};
    }}

    /* Form Inputs */
    QLineEdit, QSpinBox, QComboBox {{
        background-color: {theme.card_bg};
        border: 1px solid {theme.card_border};
        border-radius: 6px;
        padding: 8px 12px;
        color: {theme.text_primary};
        font-size: 13px;
    }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
        border: 1px solid {theme.accent};
    }}

    /* Checkbox */
    QCheckBox {{
        font-size: 13px;
        color: {theme.text_primary};
        spacing: 8px;
    }}

    /* Progress Bar */
    QProgressBar {{
        border: 1px solid {theme.card_border};
        border-radius: 5px;
        background-color: {theme.neutral_bg};
        text-align: center;
        height: 14px;
        font-size: 10px;
        color: {theme.text_secondary};
    }}
    QProgressBar::chunk {{
        background-color: {theme.accent};
        border-radius: 4px;
    }}

    QTextEdit, QPlainTextEdit {{
        background-color: {theme.card_bg};
        border: 1px solid {theme.card_border};
        border-radius: 6px;
        color: {theme.text_primary};
        font-family: {FONT_MONO};
        font-size: 12px;
    }}
    """
