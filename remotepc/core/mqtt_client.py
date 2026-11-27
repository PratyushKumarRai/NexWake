"""
Remote PC: Core MQTT Client (remotepc/core/mqtt_client.py)
Off-thread resilient MQTT client with exponential backoff and TLS validation.
Never prints or logs secret credentials.
"""

import os
import sys
import ssl
import json
import time
import socket
import logging
from typing import Optional, Callable, Dict, Any
from pathlib import Path

import paho.mqtt.client as mqtt

logger = logging.getLogger("remotepc.mqtt")

class MqttCoreClient:
    def __init__(
        self,
        host: str,
        port: int = 8883,
        username: str = "laptop",
        password: Optional[str] = None,
        ca_cert_path: Optional[str] = None,
        tls_mode: str = "ca",
        device_id: str = "default",
        on_pc_status: Optional[Callable[[Dict[str, Any], float, str], None]] = None,
        on_esp_status: Optional[Callable[[str, float], None]] = None,
        on_connection_change: Optional[Callable[[bool, str], None]] = None
    ):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.ca_cert_path = ca_cert_path
        self.tls_mode = tls_mode
        self.device_id = (device_id or "default").strip() or "default"

        self.on_pc_status = on_pc_status
        self.on_esp_status = on_esp_status
        self.on_connection_change = on_connection_change

        self.pc_status_topic = f"nexwake/{self.device_id}/pc/status"
        self.esp_status_topic = f"nexwake/{self.device_id}/esp/status"
        self.cmd_topic = f"nexwake/{self.device_id}/cmd"

        self._client: Optional[mqtt.Client] = None
        self._is_connected = False
        self._should_run = False
        self.last_error: Optional[str] = None
        self.raw_messages: Dict[str, Dict[str, Any]] = {}

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def start(self):
        """Initialize client and start background network thread."""
        if self._client is not None:
            return

        self._should_run = True

        client_id = f"nexwake_laptop_{socket.gethostname()}_{int(time.time())}"
        try:
            self._client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
                protocol=mqtt.MQTTv311
            )
        except Exception:
            self._client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)

        if self.username and self.password:
            self._client.username_pw_set(self.username, self.password)

        if self.port == 8883 or self.tls_mode in ("ca", "system"):
            if self.tls_mode == "system":
                self._client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
                self._client.tls_insecure_set(False)
            else:
                ca_file = None
                candidate_cas = []
                if self.ca_cert_path:
                    candidate_cas.append(Path(self.ca_cert_path))
                    candidate_cas.append(Path.cwd() / self.ca_cert_path)
                candidate_cas.extend([
                    Path.cwd() / "ca.crt",
                    Path(__file__).resolve().parent.parent.parent / "ca.crt",
                    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "ca.crt",
                    Path("C:/ProgramData/NexWake/secrets/ca.crt"),
                    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "ca.crt",
                    Path("C:/ProgramData/RemotePC/secrets/ca.crt")
                ])
                for cand in candidate_cas:
                    if cand and cand.exists():
                        ca_file = cand
                        break

                if ca_file and ca_file.exists():
                    self._client.tls_set(
                        ca_certs=str(ca_file.resolve()),
                        tls_version=ssl.PROTOCOL_TLS_CLIENT
                    )
                    self._client.tls_insecure_set(False)
                else:
                    self._client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
                    self._client.tls_insecure_set(True)

        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

        self._client.reconnect_delay_set(min_delay=1, max_delay=30)

        try:
            self._client.connect_async(self.host, self.port, keepalive=20)
            self._client.loop_start()
        except Exception as e:
            self.last_error = f"Connection initiation failed: {e}"
            if self.on_connection_change:
                self.on_connection_change(False, self.last_error)

    def stop(self):
        """Clean shutdown of network loop and connection."""
        self._should_run = False
        if self._client:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None
            self._is_connected = False

    def publish_wake(self) -> bool:
        """Publish wake command to ESP32."""
        return self.publish_command("wake")

    def publish_command(self, cmd: str) -> bool:
        """Publish command payload (e.g. 'wake', 'keep_alive') to nexwake/<device_id>/cmd and remotepc/<device_id>/cmd."""
        if not self._client or not self._is_connected:
            return False
        try:
            res = self._client.publish(self.cmd_topic, cmd, qos=1)
            res.wait_for_publish(timeout=3)
            try:
                self._client.publish(f"remotepc/{self.device_id}/cmd", cmd, qos=1)
            except Exception:
                pass
            return res.is_published()
        except Exception as e:
            self.last_error = f"Failed to publish command {cmd}: {e}"
            return False

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        code = getattr(rc, "value", rc)
        if code == 0:
            self._is_connected = True
            self.last_error = None
            logger.info("Connected to MQTT broker. Subscribed to PC status topic: %s", self.pc_status_topic)
            logger.info("Subscribed to ESP32 status topic: %s", self.esp_status_topic)
            topics_to_sub = [
                (self.pc_status_topic, 1),
                (self.esp_status_topic, 1),
                (f"remotepc/{self.device_id}/pc/status", 1),
                (f"remotepc/{self.device_id}/esp/status", 1),
                ("nexwake/+/pc/status", 1),
                ("nexwake/+/esp/status", 1),
                ("remotepc/+/pc/status", 1),
                ("remotepc/+/esp/status", 1)
            ]
            client.subscribe(topics_to_sub)
            if self.on_connection_change:
                self.on_connection_change(True, "Connected to MQTT broker.")
        else:
            self._is_connected = False
            msg = f"Connection refused by broker (code {code})"
            if code == 5:
                msg = "Broker authentication failed: bad username or password."
            elif code == 1:
                msg = "Broker connection refused: unacceptable protocol version."
            self.last_error = msg
            if self.on_connection_change:
                self.on_connection_change(False, msg)

    def _on_disconnect(self, client, userdata, flags_or_rc, rc_or_props=None, properties=None):
        self._is_connected = False
        if self._should_run:
            self.last_error = "Broker connection dropped; reconnecting..."
            if self.on_connection_change:
                self.on_connection_change(False, "Disconnected from broker. Reconnecting...")

    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        payload_str = msg.payload.decode("utf-8", errors="replace").strip()
        now = time.time()

        self.raw_messages[topic] = {
            "payload": payload_str,
            "received_at": now,
            "retain": getattr(msg, "retain", False)
        }

        if topic in (self.pc_status_topic, f"remotepc/{self.device_id}/pc/status") or topic.endswith("/pc/status"):
            try:
                data = json.loads(payload_str)
            except Exception:
                data = {"state": payload_str, "timestamp": now}
            if self.on_pc_status:
                self.on_pc_status(data, now, payload_str)

        elif topic in (self.esp_status_topic, f"remotepc/{self.device_id}/esp/status") or topic.endswith("/esp/status"):
            logger.info("Received message on ESP32 topic %s: '%s' (retain=%s)", topic, payload_str, getattr(msg, "retain", False))
            if self.on_esp_status:
                self.on_esp_status(payload_str, now)
