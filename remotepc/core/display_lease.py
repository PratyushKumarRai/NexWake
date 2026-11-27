"""
Remote PC: Display Lease Client & Protocol (remotepc/core/display_lease.py)
Manages the active session lease ping sent from Laptop to Host PC every 5 seconds.
If the lease stops for 10 seconds (due to network drop, lid close, taskkill, or disconnect),
the PC display helper automatically restores the native 2560x1440 @ 180 Hz mode.
"""

import os
import sys
import time
import json
import logging
import threading
from typing import Optional, Tuple, Any

logger = logging.getLogger("remotepc.display_lease")

LEASE_PING_INTERVAL_SECONDS = 5.0
LEASE_TIMEOUT_SECONDS = 10.0

class DisplayLeaseSender:
    """
    Background worker running on the laptop during an active remote session.
    Pings the host PC every 5 seconds to maintain the matched resolution lease.
    """
    def __init__(self, mqtt_client: Any, device_id: str = "default", target_res: Optional[Tuple[int, int]] = None):
        self.mqtt_client = mqtt_client
        self.device_id = device_id
        self.target_res = target_res or (1366, 768)
        self.running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Start the background lease ping loop."""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._run_loop, name="DisplayLeaseSender", daemon=True)
        self._thread.start()
        logger.info("Display lease sender started (target: %dx%d, interval: %.1fs)",
                    self.target_res[0], self.target_res[1], LEASE_PING_INTERVAL_SECONDS)

    def stop(self):
        """Stop sending lease pings and send an immediate restore notice."""
        if not self.running:
            return
        self.running = False
        logger.info("Stopping display lease sender and sending restore notice...")
        self._send_restore_notice()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def _send_ping(self):
        """Send authenticated lease ping over the existing command path."""
        if not self.mqtt_client:
            return
        topic = f"nexwake/{self.device_id}/cmd"
        payload = json.dumps({
            "action": "display_lease",
            "width": self.target_res[0],
            "height": self.target_res[1],
            "timestamp": int(time.time()),
            "lease_seconds": int(LEASE_TIMEOUT_SECONDS)
        })
        try:
            # Check if paho client or wrapper
            if hasattr(self.mqtt_client, "publish"):
                self.mqtt_client.publish(topic, payload, qos=1)
            elif hasattr(self.mqtt_client, "_client"):
                self.mqtt_client._client.publish(topic, payload, qos=1)
            logger.debug("Lease ping sent to %s", topic)
        except Exception as e:
            logger.debug("Failed sending display lease ping: %s", e)

    def _send_restore_notice(self):
        """Send clean release notification on normal disconnect."""
        if not self.mqtt_client:
            return
        topic = f"nexwake/{self.device_id}/cmd"
        payload = json.dumps({
            "action": "restore_native",
            "timestamp": int(time.time())
        })
        try:
            if hasattr(self.mqtt_client, "publish"):
                self.mqtt_client.publish(topic, payload, qos=1)
            elif hasattr(self.mqtt_client, "_client"):
                self.mqtt_client._client.publish(topic, payload, qos=1)
        except Exception:
            pass

    def _run_loop(self):
        """Pings every 5 seconds while RustDesk process remains active."""
        from remotepc.core.view_style import is_rustdesk_running

        # Initial ping
        self._send_ping()

        # Wait a short grace period for RustDesk window to initialize
        time.sleep(2.0)

        while self.running:
            try:
                # Check if RustDesk is still running on laptop
                if not is_rustdesk_running():
                    logger.info("RustDesk client process has ended on laptop. Stopping lease pings.")
                    self.stop()
                    break

                self._send_ping()
                time.sleep(LEASE_PING_INTERVAL_SECONDS)
            except Exception as e:
                logger.debug("Error in lease loop: %s", e)
                time.sleep(LEASE_PING_INTERVAL_SECONDS)
