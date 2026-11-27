"""
Remote PC: UI Theme and Stylesheet Engine (pc_app/ui/theme.py)
Provides Light & Dark themes unified under the Remote PC Design System.
"""

from dataclasses import dataclass
from PySide6.QtGui import QPalette, QColor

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
    SIDEBAR_WIDTH, CARD_RADIUS,
    FONT_FAMILY, FONT_MONO
)

@dataclass
class ThemeColors:
    name: str
    bg_window: str
    bg_sidebar: str
    bg_card: str
    card_bg: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_soft: str
    accent_hover: str
    accent_text: str
    border: str
    badge_green_bg: str
    badge_green_fg: str
    badge_amber_bg: str
    badge_amber_fg: str
    badge_red_bg: str
    badge_red_fg: str
    badge_grey_bg: str
    badge_grey_fg: str
    banner_bg: str
    banner_border: str
    banner_fg: str
    card_radius: int = CARD_RADIUS
    sidebar_width: int = SIDEBAR_WIDTH

    @property
    def window_bg(self) -> str:
        return self.bg_window

LIGHT_THEME = ThemeColors(
    name="light",
    bg_window=BG_PRIMARY_LIGHT,       # #F8F9FA
    bg_sidebar=BG_SIDEBAR_LIGHT,     # #F0F2F5
    bg_card=BG_CARD_LIGHT,           # #FFFFFF
    card_bg=BG_CARD_LIGHT,
    text_primary=TEXT_PRIMARY_LIGHT, # #111827
    text_secondary=TEXT_SECONDARY_LIGHT, # #6B7280
    text_muted=TEXT_MUTED_LIGHT,     # #9CA3AF
    accent=ACCENT,                   # #2563EB
    accent_soft=ACCENT_SOFT_LIGHT,   # #EFF6FF
    accent_hover=ACCENT_HOVER,       # #1D4ED8
    accent_text=ACCENT_TEXT,         # #FFFFFF
    border=BORDER_LIGHT,             # #E5E7EB
    badge_green_bg=SUCCESS_BG,       # #DCFCE7
    badge_green_fg=SUCCESS,          # #16A34A
    badge_amber_bg=WARNING_BG,       # #FEF3C7
    badge_amber_fg=WARNING,          # #D97706
    badge_red_bg=DANGER_BG,          # #FEE2E2
    badge_red_fg=DANGER,             # #DC2626
    badge_grey_bg="#F3F4F6",
    badge_grey_fg="#4B5563",
    banner_bg="#FEF3C7",
    banner_border="#F59E0B",
    banner_fg="#92400E"
)

DARK_THEME = ThemeColors(
    name="dark",
    bg_window=BG_PRIMARY_DARK,        # #1A1D23
    bg_sidebar=BG_SIDEBAR_DARK,       # #161920
    bg_card=BG_CARD_DARK,             # #242830
    card_bg=BG_CARD_DARK,
    text_primary=TEXT_PRIMARY_DARK,   # #F1F5F9
    text_secondary=TEXT_SECONDARY_DARK, # #94A3B8
    text_muted=TEXT_MUTED_DARK,       # #64748B
    accent=ACCENT,                    # #2563EB
    accent_soft=ACCENT_SOFT_DARK,     # #1E3A5F
    accent_hover=ACCENT_HOVER,
    accent_text=ACCENT_TEXT,
    border=BORDER_DARK,               # #2D3340
    badge_green_bg="#064E3B",
    badge_green_fg="#34D399",
    badge_amber_bg="#78350F",
    badge_amber_fg="#FBBF24",
    badge_red_bg="#7F1D1D",
    badge_red_fg="#F87171",
    badge_grey_bg="#2D3340",
    badge_grey_fg="#94A3B8",
    banner_bg="#2D2211",
    banner_border="#B45309",
    banner_fg="#FDE68A"
)

def get_qss(theme: ThemeColors) -> str:
    """Generate global stylesheet based on Remote PC Design System tokens."""
    return f"""
    QWidget {{
        font-family: {FONT_FAMILY};
        font-size: 13px;
        color: {theme.text_primary};
        background-color: {theme.bg_window};
    }}

    QMainWindow {{
        background-color: {theme.bg_window};
    }}

    QScrollArea, QScrollArea > QWidget {{
        border: none;
        background-color: {theme.bg_window};
    }}

    QLabel {{
        background-color: transparent;
        border: none;
        color: {theme.text_primary};
    }}

    /* Sidebar Navigation (220px fixed width, bg-sidebar) */
    #Sidebar {{
        background-color: {theme.bg_sidebar};
        border-right: 1px solid {theme.border};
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
        background-color: {theme.border};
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

    /* Content Cards (10px radius, 1px border) */
    .card, QFrame.card, QFrame[card="true"],
    #StatusCard, #IDCard, #WatchdogCard, #PwdCard, #DispCard,
    #AgentStatusCard, #AuditCard, #AgentLogsCard,
    #ChecklistCard, #FormCard, #HardwareBanner,
    #ChecklistRow, #MacCard, #BannerWarning, #BannerRepair,
    #RepairBanner, #WakeCard, #EspCard, #NetworkCard,
    #SystemSettingsCard, #IdleShutdownCard, #NetworkSettingsCard,
    #SysSettingsCard, #NetSettingsCard, #ServerFormCard,
    #StepsCard, #ActionCard, #LaptopListCard, #LaptopEmptyCard,
    #ESP32PortCard, #ESP32ProvCard,
    #LaptopStatusCard, #PairedLaptopCard {{
        background-color: {theme.bg_card};
        border: 1px solid {theme.border};
        border-radius: {theme.card_radius}px;
    }}

    /* Buttons */
    QPushButton {{
        height: 32px;
        min-height: 32px;
        padding: 0 14px;
        border-radius: 6px;
        font-weight: 500;
        font-size: 13px;
        border: 1px solid {theme.border};
        background-color: {theme.bg_card};
        color: {theme.text_primary};
        outline: none;
    }}

    QPushButton:hover {{
        background-color: {theme.border};
    }}

    QPushButton.btn-primary {{
        height: 36px;
        min-height: 36px;
        background-color: {theme.accent};
        color: {theme.accent_text};
        border: 1px solid {theme.accent};
        font-weight: 600;
    }}

    QPushButton.btn-primary:hover {{
        background-color: {theme.accent_hover};
    }}

    QPushButton.btn-secondary {{
        height: 32px;
        min-height: 32px;
        background-color: transparent;
        color: {theme.text_primary};
        border: 1px solid {theme.border};
    }}

    QPushButton.btn-secondary:hover {{
        background-color: {theme.border};
    }}

    QPushButton.btn-outline {{
        height: 32px;
        min-height: 32px;
        background-color: transparent;
        color: {theme.accent};
        border: 1px solid {theme.accent};
        font-weight: 600;
    }}

    QPushButton.btn-outline:hover {{
        background-color: {theme.accent_soft};
    }}

    QPushButton.btn-danger {{
        height: 32px;
        min-height: 32px;
        background-color: {theme.badge_red_bg};
        color: {theme.badge_red_fg};
        border: 1px solid {theme.badge_red_fg};
    }}

    QPushButton.btn-small {{
        height: 26px;
        min-height: 26px;
        padding: 0 10px;
        font-size: 12px;
        font-weight: 500;
        border-radius: 13px;
    }}

    /* Form Controls */
    QLineEdit, QSpinBox, QComboBox {{
        height: 32px;
        min-height: 32px;
        padding: 4px 10px;
        border: 1px solid {theme.border};
        border-radius: 6px;
        background-color: {theme.bg_card};
        color: {theme.text_primary};
        font-size: 13px;
        selection-background-color: {theme.accent};
    }}

    QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
        border: 1px solid {theme.accent};
    }}

    QComboBox QAbstractItemView {{
        border: 1px solid {theme.border};
        background-color: {theme.bg_card};
        color: {theme.text_primary};
        selection-background-color: {theme.accent_soft};
        selection-color: {theme.accent};
    }}

    /* Terminal Output (Dark background with green monospace text) */
    QPlainTextEdit.terminal-box, QPlainTextEdit#txt_output {{
        border: 1px solid {theme.border};
        border-radius: 6px;
        background-color: #0D1117;
        color: #4ADE80;
        font-family: {FONT_MONO};
        font-size: 12px;
        padding: 10px;
    }}

    /* Tables (Alternating rows with 12px padding) */
    QTableWidget {{
        background-color: {theme.bg_card};
        alternate-background-color: {theme.bg_sidebar};
        border: 1px solid {theme.border};
        border-radius: 6px;
        gridline-color: transparent;
        font-size: 12px;
        color: {theme.text_primary};
    }}

    QTableWidget::item {{
        padding: 8px 12px;
        border-bottom: 1px solid {theme.border};
        color: {theme.text_primary};
    }}

    QTableWidget::item:selected {{
        background-color: {theme.accent_soft};
        color: {theme.accent};
    }}

    QHeaderView::section {{
        background-color: {theme.bg_sidebar};
        color: {theme.text_secondary};
        font-weight: 600;
        font-size: 12px;
        border: none;
        border-bottom: 1px solid {theme.border};
        padding: 8px 12px;
    }}

    /* UAC Elevation Banner */
    #ElevationBanner {{
        background-color: {theme.banner_bg};
        border: 1px solid {theme.banner_border};
        border-left: 4px solid #D97706;
        border-radius: 6px;
        padding: 10px 14px;
        color: {theme.banner_fg};
    }}

    /* Horizontal & Vertical Scrollbars */
    QScrollBar:horizontal {{
        height: 8px;
        background: transparent;
    }}
    QScrollBar::handle:horizontal {{
        background: {theme.border};
        border-radius: 4px;
        min-width: 20px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {theme.text_muted};
    }}
    QScrollBar:vertical {{
        width: 8px;
        background: transparent;
    }}
    QScrollBar::handle:vertical {{
        background: {theme.border};
        border-radius: 4px;
        min-height: 20px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {theme.text_muted};
    }}
    """
