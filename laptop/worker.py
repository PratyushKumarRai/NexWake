"""
Remote PC: Dashboard QThread Worker (laptop/worker.py)
Off-UI-thread worker managing the MQTT client, timer ticks, and wake controller.
Emits Qt signals to ensure zero UI thread blocking.
"""

import time
import logging
from typing import Optional
from PySide6.QtCore import QObject, QThread, Signal, QTimer, Slot

logger = logging.getLogger("laptop.worker")

from remotepc.core.models import (
    DeviceState, WakeStep, PCHeartbeat, ESPStatus, SystemStateResult
)
from remotepc.core.config_store import ConfigStore
from remotepc.core.state_machine import evaluate_system_state
from remotepc.core.mqtt_client import MqttCoreClient
from remotepc.core.wake_controller import WakeController
from remotepc.core.rustdesk_launcher import RustDeskLauncher

class DashboardWorker(QObject):
    state_evaluated = Signal(SystemStateResult)
    pc_heartbeat_received = Signal(PCHeartbeat)
    esp_status_received = Signal(ESPStatus)
    connection_changed = Signal(bool, str)
    wake_step_changed = Signal(WakeStep, int)
    wake_completed = Signal(bool, str)
    display_notice_updated = Signal(str)

    def __init__(self, config_store: ConfigStore):
        super().__init__()
        self.config_store = config_store

        self._pc_heartbeat: Optional[PCHeartbeat] = None
        self._esp_status: Optional[ESPStatus] = None
        self._mqtt_client: Optional[MqttCoreClient] = None
        self._wake_controller: Optional[WakeController] = None
        self._tick_timer: Optional[QTimer] = None
        self._display_lease_sender: Optional[Any] = None

    @property
    def mqtt_client(self) -> Optional[MqttCoreClient]:
        return self._mqtt_client

    @property
    def pc_heartbeat(self) -> Optional[PCHeartbeat]:
        return self._pc_heartbeat

    @property
    def esp_status(self) -> Optional[ESPStatus]:
        return self._esp_status

    @Slot()
    def start(self):
        """Called once background QThread starts."""
        cfg = self.config_store.config
        broker_pwd = self.config_store.get_broker_password()
        broker_user = getattr(cfg, "broker_username", "laptop") or "laptop"
        if broker_user.startswith("laptop_") and any(c.isdigit() for c in broker_user):
            broker_user = "laptop"
        device_id = getattr(cfg, "device_id", "default") or "default"

        # Initialize MQTT Core Client
        self._mqtt_client = MqttCoreClient(
            host=cfg.broker_host,
            port=cfg.broker_port,
            username=broker_user,
            password=broker_pwd,
            ca_cert_path=cfg.ca_cert_path,
            tls_mode=cfg.tls_mode,
            device_id=device_id,
            on_pc_status=self._on_pc_status_raw,
            on_esp_status=self._on_esp_status_raw,
            on_connection_change=self._on_conn_change_raw
        )

        # Initialize Wake Controller
        self._wake_controller = WakeController(
            mqtt_client=self._mqtt_client,
            timeout_seconds=cfg.wake_timeout_seconds,
            pc_mac=getattr(cfg, "pc_mac", ""),
            on_step_change=self._on_wake_step_raw,
            on_complete=self._on_wake_complete_raw
        )

        # Start 1-second interval timer for smooth state evaluation and countdown
        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._evaluate_and_emit)
        self._tick_timer.start(1000)

        # Connect network
        self._mqtt_client.start()
        self._evaluate_and_emit()

    @Slot()
    def stop(self):
        """Clean shutdown of background tasks."""
        if self._tick_timer:
            self._tick_timer.stop()
        if self._wake_controller:
            self._wake_controller.cancel()
        if self._mqtt_client:
            self._mqtt_client.stop()

    @Slot()
    def trigger_wake_and_connect(self):
        """User pressed 'Wake and connect' or 'Try wake anyway'."""
        if not self._wake_controller or not self._mqtt_client:
            return

        cfg = self.config_store.config
        if self._wake_controller:
            self._wake_controller.pc_mac = getattr(cfg, "pc_mac", "")
        rd_pwd = self.config_store.get_rustdesk_password()
        current_rd_id = self._pc_heartbeat.rustdesk_id if self._pc_heartbeat else None

        disp_mode = getattr(cfg, "display_mode", "match")
        target_res = None
        if disp_mode == "match":
            if self._pc_heartbeat and getattr(self._pc_heartbeat, "sign_in_screen", False):
                logger.info("PC is at the Windows sign-in screen; resolution matching is disabled until login. Falling back to Scale to fit.")
                target_res = None
            elif self._pc_heartbeat and getattr(self._pc_heartbeat, "display_helper_status", "") == "offline":
                logger.info("Display helper is not running on PC; falling back to Scale to fit.")
                target_res = None
            else:
                try:
                    from remotepc.core.view_style import get_local_screen_resolution
                    target_res = get_local_screen_resolution()
                except Exception:
                    target_res = (1366, 768)

        self._wake_controller.start_wake_sequence(
            rustdesk_id=current_rd_id,
            rustdesk_password=rd_pwd,
            scale_adaptive=cfg.scale_adaptive,
            target_resolution=target_res
        )
        self._evaluate_and_emit()

    @Slot()
    def cancel_wake(self):
        """User pressed 'Cancel' during waking up."""
        if self._wake_controller:
            self._wake_controller.cancel()
        self._evaluate_and_emit()

    @Slot()
    def trigger_direct_connect(self):
        """User pressed 'Connect' while PC is already On or 'Connect anyway'."""
        if self._wake_controller and self._wake_controller.is_active:
            self._wake_controller.cancel()

        cfg = self.config_store.config
        if self._wake_controller:
            self._wake_controller.pc_mac = getattr(cfg, "pc_mac", "")
        rd_pwd = self.config_store.get_rustdesk_password()
        target_id = (self._pc_heartbeat.rustdesk_id if self._pc_heartbeat and self._pc_heartbeat.rustdesk_id else (cfg.last_rustdesk_id or ""))

        disp_mode = getattr(cfg, "display_mode", "match")
        target_res = None

        if disp_mode == "match":
            if self._pc_heartbeat and getattr(self._pc_heartbeat, "sign_in_screen", False):
                logger.info("PC is at the Windows sign-in screen; resolution matching is disabled until login. Falling back to Scale to fit.")
                target_res = None
            elif self._pc_heartbeat and getattr(self._pc_heartbeat, "display_helper_status", "") == "offline":
                logger.info("Display helper is not running on PC; falling back to Scale to fit.")
                target_res = None
            else:
                try:
                    from remotepc.core.view_style import get_local_screen_resolution
                    target_res = get_local_screen_resolution()
                except Exception:
                    target_res = (1366, 768)

        ok, msg = RustDeskLauncher.launch(
            peer_id=target_id,
            password=rd_pwd,
            scale_adaptive=cfg.scale_adaptive,
            target_resolution=target_res
        )

        if ok and target_res:
            try:
                from remotepc.core.display_lease import DisplayLeaseSender
                if self._display_lease_sender:
                    self._display_lease_sender.stop()
                self._display_lease_sender = DisplayLeaseSender(
                    mqtt_client=self._mqtt_client,
                    device_id=cfg.device_id,
                    target_res=target_res
                )
                self._display_lease_sender.start()
            except Exception as e:
                logger.debug("Could not start display lease sender: %s", e)

        self.wake_completed.emit(ok, msg)

    @Slot()
    def trigger_test_wake(self):
        """Trigger wake from test wake dialog."""
        if self._mqtt_client:
            self._mqtt_client.publish_wake()

    @Slot()
    def send_keep_alive(self):
        """Publish keep_alive command to reset PC idle warning timer."""
        if self._mqtt_client:
            success = self._mqtt_client.publish_command("keep_alive")
            logger.info("Sent keep_alive command from dashboard: %s", success)

    def _on_pc_status_raw(self, data: dict, now: float, raw_payload: str = ""):
        hb = PCHeartbeat.from_dict(data, received_at=now, raw_payload=raw_payload)
        self._pc_heartbeat = hb
        self.pc_heartbeat_received.emit(hb)

        # Cache target RustDesk ID if present
        if hb.rustdesk_id and hb.rustdesk_id != "unknown":
            self.config_store.set_last_rustdesk_id(hb.rustdesk_id)

        # Opportunistic MAC address synchronization for local Wake-on-LAN
        mac = getattr(hb, "mac_address", None) or data.get("mac_address") or data.get("pc_mac")
        if mac and not getattr(self.config_store.config, "pc_mac", ""):
            self.config_store.config.pc_mac = str(mac)
            self.config_store.save()
            if self._wake_controller:
                self._wake_controller.pc_mac = str(mac)
            logger.info("Learned Host PC MAC address for local WoL: %s", mac)

        # Auto-sync RustDesk password if PC reports a higher pw_version or if password missing
        if hb.pw_version is not None:
            needs_sync = (hb.pw_version > self.config_store.config.pw_version) or (not self.config_store.get_rustdesk_password())
            if needs_sync:
                ok, msg = self.config_store.sync_rustdesk_password(hb.pw_version)
                logger.info("RustDesk password sync (v%s): %s", hb.pw_version, msg)
        elif self.config_store.get_pairing_key() and self.config_store.config.pw_version == 0:
            self.config_store.sync_rustdesk_password(1)

        # Notify wake controller if fresh PC heartbeat arrived
        if hb.state == "online" and self._wake_controller:
            self._wake_controller.notify_pc_online(hb.rustdesk_id, received_at=now)

        # Emit sign-in screen or helper notice for UI display adaptation
        cfg_disp_mode = getattr(self.config_store.config, "display_mode", "match")
        if hb.sign_in_screen:
            self.display_notice_updated.emit("PC is at the Windows sign-in screen. Screen matching is disabled until login — falling back to Scale to fit.")
        elif hb.display_helper_status == "offline" and cfg_disp_mode == "match":
            self.display_notice_updated.emit("Display helper is offline on PC — falling back to Scale to fit.")
        else:
            self.display_notice_updated.emit("")

        self._evaluate_and_emit()

    def _on_esp_status_raw(self, payload_str: str, now: float):
        logger.info("DashboardWorker received ESP32 raw payload: '%s' at %s", payload_str, now)
        esp = ESPStatus.from_data(payload_str, received_at=now, previous_status=self._esp_status)
        logger.info("DashboardWorker parsed ESP32 status: state=%s, ip=%s, event=%s", esp.state, esp.ip, esp.last_event)
        self._esp_status = esp
        self.esp_status_received.emit(esp)

        # Notify wake controller if ESP confirmed wake_sent
        if esp.last_event and self._wake_controller:
            self._wake_controller.notify_esp_event(esp.last_event)

        self._evaluate_and_emit()

    def _on_conn_change_raw(self, connected: bool, message: str):
        self.connection_changed.emit(connected, message)

    def _on_wake_step_raw(self, step: WakeStep, elapsed: int):
        self.wake_step_changed.emit(step, elapsed)
        self._evaluate_and_emit()

    def _on_wake_complete_raw(self, success: bool, message: str):
        self.wake_completed.emit(success, message)
        self._evaluate_and_emit()

    def _evaluate_and_emit(self):
        cfg = self.config_store.config
        is_waking = self._wake_controller.is_active if self._wake_controller else False
        wake_step = self._wake_controller.current_step if self._wake_controller else WakeStep.IDLE
        elapsed = self._wake_controller.elapsed_seconds if self._wake_controller else 0
        wake_sent_at = self._wake_controller.wake_sent_at if self._wake_controller else None
        progress_detail = self._wake_controller.wake_progress_detail if self._wake_controller else None
        esp_confirmed = self._wake_controller.esp_confirmed if self._wake_controller else None

        res = evaluate_system_state(
            pc_heartbeat=self._pc_heartbeat,
            esp_status=self._esp_status,
            is_waking=is_waking,
            wake_step=wake_step,
            elapsed_wake_seconds=elapsed,
            wake_timeout_seconds=cfg.wake_timeout_seconds,
            wake_sent_at=wake_sent_at,
            wake_progress_detail=progress_detail,
            esp_confirmed=esp_confirmed
        )
        self.state_evaluated.emit(res)
