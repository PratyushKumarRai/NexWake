"""
Remote PC: Multi-DPI Screenshot Generator (tools/render_screenshots.py)
Renders offscreen pixel-perfect PNG captures of the PySide6 Laptop Dashboard
targeted for 1280x720 displays across 100%, 125%, and 150% Windows DPI scaling factors:
- On (100%, 125%, 150% - Light & Dark)
- Off (100%, 125%, 150% - Light & Dark)
- Waking up (100%, 125%, 150% - Light & Dark)
- Not responding (100%, 125%, 150% - Light & Dark)
- Can't wake: ESP32 offline (100%, 125%, 150% - Light & Dark)
- Diagnostics Dialog (Light & Dark)
- Settings Dialog with Display Adaptation (Light & Dark)
- Guided Test Wake Dialog (Light & Dark)
"""

import os
import sys
import time
import shutil
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPixmap, QPainter
from PySide6.QtCore import Qt, QSize, QPoint

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE_DIR))

from remotepc.core.models import (
    DeviceState, ESPState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult
)
from remotepc.core.config_store import ConfigStore
from laptop.app import LaptopDashboardWindow
from laptop.ui.theme import get_theme, generate_stylesheet, LIGHT_THEME, DARK_THEME
from laptop.ui.settings_dialog import SettingsDialog
from laptop.ui.test_wake_dialog import TestWakeDialog
from laptop.ui.diagnostics_dialog import DiagnosticsDialog

OUT_DIR = WORKSPACE_DIR / "docs" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)

ARTIFACT_DIR = OUT_DIR

def render_widget_scaled(widget, output_path: Path, scale: float = 1.0, canvas_size: QSize = QSize(1280, 720)):
    """Render widget on a simulated 1280x720 canvas with the given DPI scale factor."""
    widget.adjustSize()
    w_size = widget.size()

    # Create 1280x720 canvas
    canvas = QPixmap(canvas_size)
    bg_color = widget.palette().window().color()
    canvas.fill(bg_color)

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

    # Apply scaling
    painter.scale(scale, scale)

    # Center or position widget on canvas
    scaled_w = w_size.width() * scale
    scaled_h = w_size.height() * scale
    offset_x = max(0, int((canvas_size.width() - scaled_w) / (2 * scale)))
    offset_y = max(0, int((canvas_size.height() - scaled_h) / (2 * scale)))

    widget.render(painter, QPoint(offset_x, offset_y))
    painter.end()

    canvas.save(str(output_path), "PNG")
    print(f"  ✓ Saved: {output_path.name} (scale: {int(scale*100)}%, {canvas.width()}x{canvas.height()})")

    # Copy to artifact directory if available
    if ARTIFACT_DIR.exists():
        shutil.copy2(output_path, ARTIFACT_DIR / output_path.name)

def generate_all_screenshots():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication.instance() or QApplication(sys.argv)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    now = time.time()
    mock_pc_on = PCHeartbeat(
        state="online",
        cpu_percent=4.2,
        ram_percent=33.8,
        uptime_seconds=8240,
        rustdesk_id="987654321",
        hostname="Workstation-Host",
        received_at=now - 4
    )
    mock_esp_on = ESPStatus(state=ESPState.ONLINE, ip="192.168.0.7", received_at=now - 3)
    mock_esp_off = ESPStatus(state=ESPState.OFFLINE, received_at=now - 120)

    states = [
        ("on", SystemStateResult(
            state=DeviceState.ON,
            title="Desktop PC is On",
            pill_label="On",
            pill_style="success",
            icon_name="check_circle",
            primary_action_label="Connect",
            primary_action_enabled=True,
            explanation="Desktop PC is reporting online with active heartbeats (received 4s ago)."
        ), mock_pc_on, mock_esp_on),

        ("off", SystemStateResult(
            state=DeviceState.OFF,
            title="Desktop PC is Off",
            pill_label="Off",
            pill_style="neutral",
            icon_name="power",
            primary_action_label="Wake and connect",
            primary_action_enabled=True,
            hint_text="PC is completely shut down or sleeping. Press 'Wake and connect' to cold-boot via ESP32.",
            explanation="PC is offline (clean shutdown). ESP32 is online and ready."
        ), None, mock_esp_on),

        ("waking", SystemStateResult(
            state=DeviceState.WAKING,
            title="Waking Up PC...",
            pill_label="Waking up",
            pill_style="warning",
            icon_name="spinner",
            primary_action_label="Cancel",
            primary_action_enabled=True,
            wake_step=WakeStep.WAITING_FOR_BOOT,
            elapsed_seconds=18,
            timeout_seconds=180,
            hint_text="Wake packet sent. Waiting for Windows to boot...",
            explanation="Wake sequence in progress (waiting_for_boot). Waiting for fresh post-wake heartbeat."
        ), None, mock_esp_on),

        ("not_responding", SystemStateResult(
            state=DeviceState.NOT_RESPONDING,
            title="Desktop PC Not Responding",
            pill_label="Not responding",
            pill_style="danger",
            icon_name="alert_triangle",
            primary_action_label="Try wake anyway",
            primary_action_enabled=True,
            hint_text="PC missed recent heartbeats (last received 35s ago, threshold: 25s). It may be asleep, locked, or hung.",
            explanation="PC missed recent heartbeats. System may be suspended in sleep mode."
        ), None, mock_esp_on),

        ("esp_offline", SystemStateResult(
            state=DeviceState.CANT_WAKE_ESP_OFFLINE,
            title="ESP32 Receiver Offline",
            pill_label="Can't wake: ESP32 offline",
            pill_style="danger",
            icon_name="wifi_off",
            primary_action_label="Try wake anyway",
            primary_action_enabled=True,
            hint_text="The ESP32 Wake-on-LAN hardware reported offline via broker last-will. Ensure it is plugged into USB power.",
            explanation="PC is off and ESP32 published offline. User is never blocked from trying to wake."
        ), None, mock_esp_off)
    ]

    themes = [("dark", DARK_THEME), ("light", LIGHT_THEME)]
    scales = [
        (1.0, "100"),
        (1.25, "125"),
        (1.5, "150")
    ]

    print("=================================================================")
    print(" Remote PC: Generating Multi-DPI 1280x720 Screenshots")
    print("=================================================================")

    for theme_name, theme in themes:
        print(f"\n[Theme: {theme_name.upper()}]")

        win = LaptopDashboardWindow()
        win.theme = theme
        win.setStyleSheet(generate_stylesheet(theme))
        win.resize(960, 580)
        win.stack.setCurrentIndex(1)

        for state_name, res, pc_hb, esp_st in states:
            win._on_state_evaluated(res)
            if pc_hb:
                win._on_pc_heartbeat(pc_hb)
            if esp_st:
                win._on_esp_status(esp_st)

            for scale_val, scale_str in scales:
                out_file = OUT_DIR / f"dashboard_{state_name}_{scale_str}_{theme_name}.png"
                render_widget_scaled(win, out_file, scale=scale_val, canvas_size=QSize(1280, 720))

        # Diagnostics Dialog
        raw_msgs = {
            "remotepc/default/pc/status": {
                "payload": '{"state":"online","hostname":"Workstation-Host","cpu_percent":4.2,"ram_percent":33.8,"uptime_seconds":8240,"rustdesk_id":"987654321"}',
                "received_at": now - 4,
                "retain": True
            },
            "remotepc/default/esp/status": {
                "payload": "online",
                "received_at": now - 3,
                "retain": True
            }
        }
        diag_dlg = DiagnosticsDialog(
            theme=theme,
            broker_host="broker.example.com",
            broker_port=8883,
            device_id="default",
            is_connected=True,
            last_error=None,
            raw_messages=raw_msgs,
            pc_heartbeat=mock_pc_on,
            esp_status=mock_esp_on,
            current_state=states[0][1]
        )
        diag_dlg.setStyleSheet(generate_stylesheet(theme))
        diag_dlg.resize(720, 540)
        out_diag = OUT_DIR / f"diagnostics_dialog_{theme_name}.png"
        render_widget_scaled(diag_dlg, out_diag, scale=1.0, canvas_size=QSize(1280, 720))

        # Settings Dialog
        cfg_store = ConfigStore()
        dlg = SettingsDialog(cfg_store, theme)
        dlg.setStyleSheet(generate_stylesheet(theme))
        dlg.resize(580, 500)
        out_settings = OUT_DIR / f"settings_dialog_{theme_name}.png"
        render_widget_scaled(dlg, out_settings, scale=1.0, canvas_size=QSize(1280, 720))

        # Guided Test Wake Dialog
        wake_dlg = TestWakeDialog(theme)
        wake_dlg.setStyleSheet(generate_stylesheet(theme))
        wake_dlg.resize(500, 380)
        out_wake = OUT_DIR / f"test_wake_dialog_{theme_name}.png"
        render_widget_scaled(wake_dlg, out_wake, scale=1.0, canvas_size=QSize(1280, 720))

    print("\n=================================================================")
    print(f" All multi-scale screenshots generated in: {OUT_DIR}")
    print("=================================================================\n")

if __name__ == "__main__":
    generate_all_screenshots()
