"""
Remote PC: Shared Design System Constants & Typography (remotepc/core/design_system.py)
Defines uniform colors, typography, sizing, and spacing scale for both PC app and Laptop dashboard.
"""

# Color Palette
BG_PRIMARY_LIGHT = "#F0F2F5"
BG_PRIMARY_DARK = "#1A1D23"

BG_CARD_LIGHT = "#FFFFFF"
BG_CARD_DARK = "#242830"

BG_SIDEBAR_LIGHT = "#F0F2F5"
BG_SIDEBAR_DARK = "#161920"

ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
ACCENT_TEXT = "#FFFFFF"

ACCENT_SOFT_LIGHT = "#EFF6FF"
ACCENT_SOFT_DARK = "#1E3A5F"

TEXT_PRIMARY_LIGHT = "#111827"
TEXT_PRIMARY_DARK = "#F1F5F9"

TEXT_SECONDARY_LIGHT = "#6B7280"
TEXT_SECONDARY_DARK = "#94A3B8"

TEXT_MUTED_LIGHT = "#9CA3AF"
TEXT_MUTED_DARK = "#64748B"

SUCCESS = "#16A34A"
SUCCESS_BG = "#DCFCE7"

WARNING = "#D97706"
WARNING_BG = "#FEF3C7"

DANGER = "#DC2626"
DANGER_BG = "#FEE2E2"

BORDER_LIGHT = "#E5E7EB"
BORDER_DARK = "#2D3340"

# Layout Dimensions
SIDEBAR_WIDTH = 220
CARD_RADIUS = 10
CARD_SHADOW = "0 1px 3px rgba(0,0,0,0.08)"

# Typography Stacks
FONT_FAMILY = '"Segoe UI", system-ui, -apple-system, sans-serif'
FONT_MONO = '"Cascadia Code", "Consolas", monospace'

# Strict Spacing Scale (4, 8, 12, 16, 24, 32px)
SPACE_4 = 4
SPACE_8 = 8
SPACE_12 = 12
SPACE_16 = 16
SPACE_24 = 24
SPACE_32 = 32

def format_human_status(raw_state: str) -> str:
    """Map raw telemetry or process state strings into clean, human-readable labels."""
    mapping = {
        "online": "Online",
        "running": "Running",
        "offline": "Offline",
        "stopped": "Stopped",
        "idle": "Idle",
        "matching": "Matching Resolution",
        "restoring": "Restoring Display",
        "idle_warning": "Idle Warning",
        "shutting_down": "Shutting Down",
        "waking": "Waking Up",
        "not_responding": "Not Responding",
        "cant_wake_esp_offline": "Can't Wake (ESP32 Offline)",
        "unknown": "Unknown",
        "sign_in_screen": "Windows Sign-in Screen",
    }
    return mapping.get(str(raw_state).lower().strip(), str(raw_state).replace("_", " ").title())
