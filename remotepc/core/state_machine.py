"""
Remote PC: Deterministic State Machine (remotepc/core/state_machine.py)
Evaluates composite system state from PC telemetry, ESP32 status, and wake controller events.
Pure, deterministic, resilient to clock drift and network transitions.
"""

import time
from typing import Optional
from remotepc.core.models import (
    DeviceState,
    ESPState,
    WakeStep,
    PCHeartbeat,
    ESPStatus,
    SystemStateResult
)

DEFAULT_HEARTBEAT_TIMEOUT = 30.0  # seconds before marked delayed / not responding
DEFAULT_ESP_TIMEOUT = 60.0        # seconds before unconfirmed ESP status falls to unknown

def evaluate_system_state(
    pc_heartbeat: Optional[PCHeartbeat],
    esp_status: Optional[ESPStatus],
    is_waking: bool = False,
    wake_step: WakeStep = WakeStep.IDLE,
    elapsed_wake_seconds: int = 0,
    wake_timeout_seconds: int = 180,
    current_time: Optional[float] = None,
    heartbeat_timeout: float = DEFAULT_HEARTBEAT_TIMEOUT,
    wake_sent_at: Optional[float] = None,
    wake_progress_detail: Optional[str] = None,
    esp_confirmed: Optional[bool] = None
) -> SystemStateResult:
    """
    Evaluate composite system state with strict freshness based on message arrival time:
    1. Wake in progress overrides non-active states until fresh boot heartbeat arrives.
    2. Fresh heartbeat (received_at <= 30s) -> ON (green).
    3. Delayed heartbeat (30s < received_at <= 60s) -> ON (Delayed) (yellow).
    4. Stale heartbeat (received_at > 60s) -> NOT RESPONDING (orange).
    5. Clean offline -> OFF (red).
    6. Absent heartbeat -> UNKNOWN (grey) ("PC: No status received yet...").
    7. ESP32 offline never blocks the user from attempting a wake.
    """
    now = current_time if current_time is not None else time.time()

    # --- 1. Freshness Check (Arrival-time based) ---
    pc_is_online = (pc_heartbeat is not None and pc_heartbeat.state in ("online", "idle_warning"))
    heartbeat_age = max(0, int(now - pc_heartbeat.received_at)) if (pc_heartbeat and pc_heartbeat.received_at > 0) else None
    pw_v: Optional[int] = pc_heartbeat.pw_version if pc_heartbeat else None

    # If wake sequence was triggered, only heartbeats that arrived AFTER wake_sent_at count
    pc_fresh = False
    if pc_is_online and heartbeat_age is not None:
        if wake_sent_at:
            if pc_heartbeat.received_at >= wake_sent_at and heartbeat_age <= 30:
                pc_fresh = True
        else:
            if heartbeat_age <= 30:
                pc_fresh = True

    # ESP32 state
    esp_state = esp_status.state if esp_status else ESPState.UNKNOWN
    esp_offline = (esp_state == ESPState.OFFLINE)
    esp_warning = " (Warning: ESP32 receiver is offline. Ensure USB power and WiFi.)" if esp_offline else ""

    # --- 2. Wake Sequence Active ---
    if is_waking:
        if pc_fresh:
            # PC has booted and reported a fresh online heartbeat!
            return SystemStateResult(
                state=DeviceState.ON,
                title="Desktop PC is On",
                pill_label="On",
                pill_style="success",
                icon_name="check_circle",
                primary_action_label="Connect",
                primary_action_enabled=True,
                hint_text="Windows is booted and ready for remote desktop.",
                explanation=f"PC boot confirmed! Fresh heartbeat arrived {heartbeat_age}s ago.",
                wake_step=WakeStep.STARTING_SESSION,
                elapsed_seconds=elapsed_wake_seconds,
                timeout_seconds=wake_timeout_seconds,
                heartbeat_age_seconds=heartbeat_age,
                esp_confirmed=esp_confirmed,
                show_connect_anyway_banner=False,
                pw_version=pw_v
            )

        step_descriptions = {
            WakeStep.SENDING_WAKE: "Sending wake command to ESP32...",
            WakeStep.WAITING_FOR_BOOT: f"Waiting for PC to start... ({elapsed_wake_seconds}s / {wake_timeout_seconds}s)",
            WakeStep.STARTING_SESSION: "PC is on. Launching remote desktop..."
        }
        hint = wake_progress_detail or step_descriptions.get(wake_step, "Waking desktop PC...")

        return SystemStateResult(
            state=DeviceState.WAKING,
            title="Waking Up PC...",
            pill_label="Waking up",
            pill_style="warning",
            icon_name="spinner",
            primary_action_label="Cancel",
            primary_action_enabled=True,
            hint_text=hint,
            explanation=f"Wake sequence in progress ({wake_step.value}). Waiting for post-wake heartbeat (elapsed {elapsed_wake_seconds}s / timeout {wake_timeout_seconds}s).",
            wake_step=wake_step,
            elapsed_seconds=elapsed_wake_seconds,
            timeout_seconds=wake_timeout_seconds,
            wake_progress_detail=wake_progress_detail,
            heartbeat_age_seconds=heartbeat_age,
            esp_confirmed=esp_confirmed,
            show_connect_anyway_banner=(elapsed_wake_seconds >= 60),
            pw_version=pw_v
        )

    # --- 3. Absent Status: Unknown (Grey) ---
    if pc_heartbeat is None:
        action_label = "Try wake anyway" if esp_offline else "Wake and connect"
        return SystemStateResult(
            state=DeviceState.UNKNOWN,
            title="Desktop PC Status Unknown",
            pill_label="Unknown",
            pill_style="neutral",
            icon_name="help_circle",
            primary_action_label=action_label,
            primary_action_enabled=True,
            hint_text=f"PC: No status received yet. The PC may be off, or the status agent may not be running. Try Wake and connect.{esp_warning}",
            explanation=f"PC: No status received yet. The PC may be off, or the status agent may not be running. Try Wake and connect.{esp_warning}",
            heartbeat_age_seconds=None,
            esp_confirmed=esp_confirmed,
            pw_version=pw_v
        )

    # --- 4. Clean Offline / Shutting Down Reported (Red) ---
    if pc_heartbeat.state in ("offline", "shutting_down"):
        action_label = "Try wake anyway" if esp_offline else "Wake and connect"
        reason_desc = f" ({pc_heartbeat.reason})" if pc_heartbeat.reason else ""
        is_shutting_down = (pc_heartbeat.state == "shutting_down")
        title = "Desktop PC is Shutting Down" if is_shutting_down else "Desktop PC is Off"
        pill = "Shutting down" if is_shutting_down else "Off"
        return SystemStateResult(
            state=DeviceState.OFF,
            title=title,
            pill_label=pill,
            pill_style="danger",
            icon_name="power",
            primary_action_label=action_label,
            primary_action_enabled=True,
            hint_text=f"{title}{reason_desc}. Press '{action_label}' to boot.{esp_warning}",
            explanation=f"{title}{reason_desc}. Press '{action_label}' to boot.{esp_warning}",
            heartbeat_age_seconds=heartbeat_age,
            esp_confirmed=esp_confirmed,
            pw_version=pw_v
        )

    # --- 5. Online Status (Fresh vs Delayed vs Not Responding) ---
    if heartbeat_age is not None and heartbeat_age <= 30:
        # Fresh Online (Green) or Idle Warning (Yellow)
        is_idle_warn = (pc_heartbeat.state == "idle_warning")
        pill_label = "Idle Warning" if is_idle_warn else "On"
        pill_style = "warning" if is_idle_warn else "success"
        hint = pc_heartbeat.reason if (is_idle_warn and pc_heartbeat.reason) else "Windows is booted and ready for remote desktop."
        return SystemStateResult(
            state=DeviceState.ON,
            title="Desktop PC is On",
            pill_label=pill_label,
            pill_style=pill_style,
            icon_name="alert_triangle" if is_idle_warn else "check_circle",
            primary_action_label="Connect",
            primary_action_enabled=True,
            hint_text=hint,
            explanation=f"Desktop PC is reporting {pc_heartbeat.state} with active heartbeats (received {heartbeat_age}s ago).",
            heartbeat_age_seconds=heartbeat_age,
            esp_confirmed=esp_confirmed,
            pw_version=pw_v
        )

    if heartbeat_age is not None and heartbeat_age <= 60:
        # Delayed Heartbeat (Yellow / Warning)
        return SystemStateResult(
            state=DeviceState.ON,
            title="Desktop PC is On",
            pill_label="On (Delayed)",
            pill_style="warning",
            icon_name="clock",
            primary_action_label="Connect",
            primary_action_enabled=True,
            hint_text=f"Heartbeat delayed (received {heartbeat_age}s ago). PC may be busy or experiencing network lag.",
            explanation=f"Desktop PC is online, but heartbeat delayed (received {heartbeat_age}s ago).",
            heartbeat_age_seconds=heartbeat_age,
            esp_confirmed=esp_confirmed,
            pw_version=pw_v
        )

    # Stale Heartbeat > 60s (Orange / Danger / Not Responding)
    action_label = "Try wake anyway"
    return SystemStateResult(
        state=DeviceState.NOT_RESPONDING,
        title="Desktop PC Not Responding",
        pill_label="Not responding",
        pill_style="warning",
        icon_name="alert_triangle",
        primary_action_label=action_label,
        primary_action_enabled=True,
        hint_text=f"PC missed heartbeats (last received {heartbeat_age}s ago). It may be asleep, locked, or hung.{esp_warning}",
        explanation=f"PC is not responding (no heartbeat received for {heartbeat_age}s). It may be asleep or locked.{esp_warning}",
        heartbeat_age_seconds=heartbeat_age,
        esp_confirmed=esp_confirmed,
        pw_version=pw_v
    )
