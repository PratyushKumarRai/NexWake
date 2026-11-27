"""
Remote PC: Core Models & Enums (remotepc/core/models.py)
Defines state representations, telemetry dataclasses, and evaluation results.
"""

import json
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional, Dict, Any

class DeviceState(str, Enum):
    ON = "on"
    OFF = "off"
    UNKNOWN = "unknown"
    WAKING = "waking"
    NOT_RESPONDING = "not_responding"
    CANT_WAKE_ESP_OFFLINE = "cant_wake_esp_offline"

class ESPState(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"

class WakeStep(str, Enum):
    IDLE = "idle"
    SENDING_WAKE = "sending_wake"
    WAITING_FOR_BOOT = "waiting_for_boot"
    STARTING_SESSION = "starting_session"

@dataclass
class PCHeartbeat:
    state: str = "offline"
    cpu_percent: Optional[float] = None
    ram_percent: Optional[float] = None
    uptime_seconds: Optional[int] = None
    rustdesk_id: Optional[str] = None
    hostname: Optional[str] = None
    timestamp: Optional[float] = None
    reason: Optional[str] = None
    pw_version: Optional[int] = None
    sign_in_screen: bool = False
    display_ready: bool = True
    display_helper_status: str = "offline"
    mac_address: Optional[str] = None
    received_at: float = 0.0
    raw_payload: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any], received_at: float, raw_payload: str = "") -> "PCHeartbeat":
        cpu = data.get("cpu_percent") if data.get("cpu_percent") is not None else data.get("cpu")
        ram = data.get("ram_percent") if data.get("ram_percent") is not None else data.get("ram")
        uptime = data.get("uptime_seconds") if data.get("uptime_seconds") is not None else data.get("uptime")
        rd_id = data.get("rustdesk_id")
        sign_in_screen = bool(data.get("sign_in_screen", False))
        display_ready = bool(data.get("display_ready", True))
        display_helper_status = str(data.get("display_helper_status", "offline"))

        pw_v = data.get("pw_version")
        try:
            pw_v = int(pw_v) if pw_v is not None else None
        except (ValueError, TypeError):
            pw_v = None

        mac = data.get("mac_address") or data.get("pc_mac")
        return cls(
            state=str(data.get("state", "offline")).lower(),
            cpu_percent=float(cpu) if cpu is not None else None,
            ram_percent=float(ram) if ram is not None else None,
            uptime_seconds=int(uptime) if uptime is not None else None,
            rustdesk_id=str(rd_id) if rd_id is not None else None,
            hostname=data.get("hostname"),
            timestamp=float(data["timestamp"]) if data.get("timestamp") is not None else None,
            reason=data.get("reason"),
            pw_version=pw_v,
            sign_in_screen=sign_in_screen,
            display_ready=display_ready,
            display_helper_status=display_helper_status,
            mac_address=str(mac) if mac else None,
            received_at=received_at,
            raw_payload=raw_payload
        )

@dataclass
class ESPStatus:
    state: ESPState = ESPState.UNKNOWN
    last_event: Optional[str] = None
    ip: Optional[str] = None
    received_at: float = 0.0
    raw_payload: str = ""

    @property
    def is_online(self) -> bool:
        return self.state == ESPState.ONLINE

    @classmethod
    def from_data(
        cls,
        payload_str: str,
        received_at: float,
        previous_status: Optional["ESPStatus"] = None
    ) -> "ESPStatus":
        payload = payload_str.strip()
        last_evt = None
        ip = None

        try:
            doc = json.loads(payload)
            st_str = str(doc.get("state", "")).lower()
            last_evt = doc.get("last_event") or doc.get("event")
            ip = doc.get("ip")
        except Exception:
            st_str = payload.lower()

        prev_state = previous_status.state if previous_status else ESPState.UNKNOWN

        if st_str == "online":
            new_state = ESPState.ONLINE
        elif st_str == "offline":
            new_state = ESPState.OFFLINE
        elif st_str == "wake_sent":
            # wake_sent does NOT change online status (if it was online, it remains online)
            new_state = prev_state if prev_state != ESPState.UNKNOWN else ESPState.ONLINE
            last_evt = "wake_sent"
        else:
            new_state = prev_state

        return cls(
            state=new_state,
            last_event=last_evt or (previous_status.last_event if previous_status else None),
            ip=ip or (previous_status.ip if previous_status else None),
            received_at=received_at,
            raw_payload=payload
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any], received_at: float) -> "ESPStatus":
        """Backward compatibility helper."""
        return cls.from_data(json.dumps(data), received_at=received_at)

@dataclass
class SystemStateResult:
    state: DeviceState
    title: str
    pill_label: str
    pill_style: str  # "success", "neutral", "warning", "danger"
    icon_name: str
    primary_action_label: str
    primary_action_enabled: bool
    hint_text: Optional[str] = None
    explanation: str = ""  # "Why am I seeing this state?"
    wake_step: WakeStep = WakeStep.IDLE
    elapsed_seconds: int = 0
    timeout_seconds: int = 180
    wake_progress_detail: Optional[str] = None
    heartbeat_age_seconds: Optional[int] = None
    can_connect_anyway: bool = True
    esp_confirmed: Optional[bool] = None
    show_connect_anyway_banner: bool = False
    pw_version: Optional[int] = None
    pw_sync_status: Optional[str] = None
