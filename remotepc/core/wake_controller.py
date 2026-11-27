"""
Remote PC: Wake Controller Orchestrator (remotepc/core/wake_controller.py)
Orchestrates the 3-step sequence:
1. Sending Wake (ESP32 command)
2. Waiting for PC to boot (heartbeat listener + countdown timer)
3. Starting RustDesk session (Scale adaptive view style + hardened password)
"""

import time
import socket
import logging
import threading
from typing import Optional, Callable, Tuple, Any

logger = logging.getLogger("remotepc.wake_controller")

def send_local_wol(mac_address: str, broadcast_ip: Optional[str] = None) -> bool:
    """
    Broadcast standard Wake-on-LAN magic packet over UDP ports 9 and 7.
    Sends 3 bursts to the global broadcast (255.255.255.255) as well as
    all active local IPv4 subnet broadcast addresses to ensure delivery across
    different router/switch configurations.
    """
    clean_mac = "".join(c for c in mac_address if c.isalnum())
    if len(clean_mac) != 12:
        logger.warning("Invalid MAC address for WoL: '%s'", mac_address)
        return False

    targets = {"255.255.255.255"}
    if broadcast_ip:
        targets.add(broadcast_ip)

    # Discover active local subnet broadcast addresses (e.g. 192.168.0.255)
    try:
        import psutil
        import ipaddress
        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                if addr.family == socket.AF_INET and not addr.address.startswith("127."):
                    if getattr(addr, "netmask", None):
                        try:
                            net = ipaddress.IPv4Network(f"{addr.address}/{addr.netmask}", strict=False)
                            targets.add(str(net.broadcast_address))
                        except Exception:
                            pass
    except Exception:
        pass

    try:
        mac_bytes = bytes.fromhex(clean_mac)
        packet = b"\xff" * 6 + mac_bytes * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # Send 3 rapid bursts separated by 50ms to defeat Wi-Fi packet drops
            for _ in range(3):
                for dest in targets:
                    try:
                        s.sendto(packet, (dest, 9))
                        s.sendto(packet, (dest, 7))
                    except Exception:
                        pass
                time.sleep(0.05)
        logger.info("Local WoL magic packet transmitted to %s on %d broadcast target(s)", mac_address, len(targets))
        return True
    except Exception as e:
        logger.warning("Local WoL broadcast failed: %s", e)
        return False

def get_primary_wired_mac() -> Optional[str]:
    """
    Dynamically discover the primary physical wired network adapter MAC address on this machine.
    Uses ultra-fast cross-platform psutil enumeration (< 15ms) without spawning subprocesses.
    Works dynamically for any PC, any motherboard, and any network adapter with zero hardcoding.
    """
    try:
        import psutil
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()

        # Prioritize active (UP) wired adapters
        for nic_name, nic_stat in stats.items():
            lower = nic_name.lower()
            if not any(k in lower for k in ["wi-fi", "wifi", "wireless", "bluetooth", "loopback", "virtual", "wlan"]):
                if nic_stat.isup:
                    for a in addrs.get(nic_name, []):
                        if getattr(a, "family", None) == psutil.AF_LINK and a.address:
                            clean = "".join(c for c in a.address if c.isalnum())
                            if len(clean) == 12 and any(c != "0" for c in clean):
                                return str(a.address)

        # Fallback to any non-virtual link
        for nic_name, addr_list in addrs.items():
            lower = nic_name.lower()
            if not any(k in lower for k in ["loopback", "virtual", "pseudo"]):
                for a in addr_list:
                    if getattr(a, "family", None) == psutil.AF_LINK and a.address:
                        clean = "".join(c for c in a.address if c.isalnum())
                        if len(clean) == 12 and any(c != "0" for c in clean):
                            return str(a.address)
    except Exception:
        pass

    return None

from remotepc.core.models import WakeStep
from remotepc.core.mqtt_client import MqttCoreClient
from remotepc.core.rustdesk_launcher import RustDeskLauncher

class WakeController:
    def __init__(
        self,
        mqtt_client: MqttCoreClient,
        timeout_seconds: int = 180,
        esp_confirm_timeout: float = 5.0,
        pc_mac: Optional[str] = None,
        on_step_change: Optional[Callable[[WakeStep, int], None]] = None,
        on_complete: Optional[Callable[[bool, str], None]] = None
    ):
        self.mqtt_client = mqtt_client
        self.timeout_seconds = timeout_seconds
        self.esp_confirm_timeout = esp_confirm_timeout
        self.pc_mac = pc_mac
        self.on_step_change = on_step_change
        self.on_complete = on_complete

        self._is_active = False
        self._step = WakeStep.IDLE
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pc_booted_event = threading.Event()
        self._esp_confirmed_event = threading.Event()
        self.esp_confirmed: Optional[bool] = None
        self.wake_progress_detail: str = ""
        self._elapsed_seconds = 0
        self._target_rd_id: Optional[str] = None
        self._rd_password: Optional[str] = None
        self._scale_adaptive: bool = True
        self._target_resolution: Optional[Tuple[int, int]] = None
        self.wake_sent_at: Optional[float] = None

    @property
    def is_active(self) -> bool:
        return self._is_active

    @property
    def current_step(self) -> WakeStep:
        return self._step

    @property
    def elapsed_seconds(self) -> int:
        return self._elapsed_seconds

    def notify_esp_event(self, event_name: str):
        """Called when ESP32 status/event arrives."""
        if event_name == "wake_sent":
            self.esp_confirmed = True
            self.wake_progress_detail = "ESP32 sent wake pulse."
            self._esp_confirmed_event.set()

    def notify_pc_online(self, rustdesk_id: Optional[str] = None, received_at: Optional[float] = None):
        """
        Called by MQTT subscriber when PC heartbeat arrives fresh online.
        Only heartbeats received AFTER the wake was sent count!
        """
        if not self._is_active:
            return

        if received_at and self.wake_sent_at:
            if received_at < self.wake_sent_at:
                # Discard old retained heartbeat published prior to this wake sequence
                return

        if rustdesk_id and rustdesk_id != "unknown":
            self._target_rd_id = rustdesk_id

        self._pc_booted_event.set()

    def start_wake_sequence(
        self,
        rustdesk_id: Optional[str] = None,
        rustdesk_password: Optional[str] = None,
        scale_adaptive: bool = True,
        target_resolution: Optional[Tuple[int, int]] = None
    ):
        """Initiates the 3-step wake and connect sequence in background thread."""
        if self._is_active:
            return

        self._target_rd_id = rustdesk_id
        self._rd_password = rustdesk_password
        self._scale_adaptive = scale_adaptive
        self._target_resolution = target_resolution
        self.wake_sent_at = time.time()

        self._is_active = True
        self._stop_event.clear()
        self._pc_booted_event.clear()
        self._esp_confirmed_event.clear()
        self.esp_confirmed = None
        self.wake_progress_detail = "Sending wake command to ESP32..."
        self._elapsed_seconds = 0

        self._thread = threading.Thread(target=self._run_sequence, daemon=True)
        self._thread.start()

    def cancel(self):
        """Immediately aborts wake sequence."""
        if not self._is_active:
            return
        self._stop_event.set()
        self._is_active = False
        self._step = WakeStep.IDLE
        self.wake_sent_at = None
        self.wake_progress_detail = ""
        if self.on_complete:
            self.on_complete(False, "Wake and connect sequence cancelled by user.")

    def _run_sequence(self):
        # Step 1: Sending Wake Command (Dual-path: local UDP WoL + cloud MQTT)
        self._step = WakeStep.SENDING_WAKE
        self.wake_progress_detail = "Sending wake command..."
        if self.on_step_change:
            self.on_step_change(self._step, self._elapsed_seconds)

        # Path A: Direct local UDP Wake-on-LAN broadcast
        mac_to_use = self.pc_mac
        if not mac_to_use:
            try:
                from remotepc.core.config_store import ConfigStore
                mac_to_use = getattr(ConfigStore().config, "pc_mac", "")
            except Exception:
                pass
        if not mac_to_use:
            # Dynamically discover local primary wired adapter MAC if running on host
            mac_to_use = get_primary_wired_mac()

        local_wol_sent = False
        if mac_to_use:
            local_wol_sent = send_local_wol(mac_to_use)
            if local_wol_sent:
                logger.info("Sent direct local Wake-on-LAN packet to %s", mac_to_use)
        else:
            logger.info("Local Wake-on-LAN skipped: Host PC MAC address not yet received or configured.")

        # Path B: Cloud MQTT to ESP32
        published = self.mqtt_client.publish_wake()
        if not published:
            time.sleep(1)
            published = self.mqtt_client.publish_wake()

        # Wait up to esp_confirm_timeout for ESP32 confirmation ("wake_sent")
        got_confirmation = self._esp_confirmed_event.wait(timeout=self.esp_confirm_timeout)
        if self._stop_event.is_set():
            return

        if got_confirmation:
            self.esp_confirmed = True
            self.wake_progress_detail = "ESP32 sent wake pulse."
        else:
            self.esp_confirmed = False
            if local_wol_sent:
                self.wake_progress_detail = "Local Wake-on-LAN magic packet broadcasted. Waiting for PC..."
            else:
                self.wake_progress_detail = "ESP32 did not confirm wake pulse; waiting for PC..."

        if self.on_step_change:
            self.on_step_change(self._step, self._elapsed_seconds)

        if self.esp_confirm_timeout >= 1.0:
            time.sleep(min(1.0, self.esp_confirm_timeout))
        if self._stop_event.is_set():
            return

        # Step 2: Waiting for PC to Boot
        self._step = WakeStep.WAITING_FOR_BOOT
        start_time = time.time()

        while not self._stop_event.is_set():
            now = time.time()
            self._elapsed_seconds = int(now - start_time)
            self.wake_progress_detail = f"Waiting for PC to start... ({self._elapsed_seconds}s / {self.timeout_seconds}s)"

            if self.on_step_change:
                self.on_step_change(self._step, self._elapsed_seconds)

            # Check if fresh PC heartbeat arrived
            if self._pc_booted_event.is_set():
                break

            # Check timeout
            if self._elapsed_seconds >= self.timeout_seconds:
                self._is_active = False
                self._step = WakeStep.IDLE
                self.wake_sent_at = None
                self.wake_progress_detail = ""
                if self.on_complete:
                    if not self.esp_confirmed:
                        timeout_msg = "Wake pulse could not be confirmed. Check ESP32 power and WiFi."
                    else:
                        timeout_msg = (
                            f"Wake pulse was sent, but the PC did not report online within {self.timeout_seconds} s. "
                            "The PC may still be booting, or Wake-on-LAN may not have triggered power-on. "
                            "Try Connect anyway if the PC looks on, or try waking again."
                        )
                    self.on_complete(False, timeout_msg)
                return

            time.sleep(1)

        if self._stop_event.is_set():
            return

        # Step 3: Starting Session
        self._step = WakeStep.STARTING_SESSION
        self.wake_progress_detail = "PC is on. Launching remote desktop..."
        if self.on_step_change:
            self.on_step_change(self._step, self._elapsed_seconds)

        target_id = self._target_rd_id or ""
        ok, msg = RustDeskLauncher.launch(
            peer_id=target_id,
            password=self._rd_password,
            scale_adaptive=self._scale_adaptive,
            target_resolution=self._target_resolution
        )

        self._is_active = False
        self._step = WakeStep.IDLE
        self.wake_sent_at = None
        self.wake_progress_detail = ""
        if self.on_complete:
            self.on_complete(ok, msg)
