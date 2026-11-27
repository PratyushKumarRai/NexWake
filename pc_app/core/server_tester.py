"""
Remote PC: Broker Connection Tester (pc_app/core/server_tester.py)
Tests broker connectivity with plain-language diagnostic reporting.
"""

import ssl
import time
from pathlib import Path
from typing import Tuple, Optional
import paho.mqtt.client as mqtt

class ServerConnectionTester:
    """Tests connectivity, TLS handshake, and authentication against MQTT broker."""

    @staticmethod
    def test_connection(host: str, port: int, tls_mode: str, ca_path: Optional[str],
                        username: str, password: str, timeout: float = 5.0) -> Tuple[bool, str]:
        """
        Attempt TLS connection and login to broker.
        Returns (success: bool, user_message: str).
        """
        if not host:
            return False, "Broker host address cannot be empty."

        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"pcapp_test_conn_{int(time.time())}"
        )

        # TLS configuration
        try:
            if tls_mode == "ca" and ca_path and Path(ca_path).exists():
                client.tls_set(ca_certs=ca_path, tls_version=ssl.PROTOCOL_TLSv1_2)
            else:
                client.tls_set()
        except ssl.SSLError as e:
            return False, f"TLS Certificate Error: Invalid CA certificate ({e})."
        except Exception as e:
            return False, f"TLS Setup Error: {e}"

        client.username_pw_set(username, password)

        result_code: Optional[int] = None
        connect_error: Optional[Exception] = None

        def on_connect(c, userdata, flags, rc, properties=None):
            nonlocal result_code
            result_code = rc

        client.on_connect = on_connect

        try:
            client.connect(host, port, keepalive=10)
            client.loop_start()

            start_t = time.time()
            while result_code is None and (time.time() - start_t) < timeout:
                time.sleep(0.1)

            client.loop_stop()
            client.disconnect()
        except (ssl.SSLCertVerificationError, ssl.SSLError) as e:
            return False, "Bad Certificate: The broker's TLS certificate could not be verified with the provided CA certificate."
        except (ConnectionRefusedError, TimeoutError, OSError) as e:
            return False, f"Unreachable: Could not reach broker at {host}:{port}. Check network connection and firewall."
        except Exception as e:
            connect_error = e

        if connect_error:
            return False, f"Connection Failed: {connect_error}"

        if result_code is None:
            return False, f"Unreachable: Connection timed out after {timeout} seconds without a response from {host}:{port}."

        if result_code == 0:
            return True, f"Success! Connected and authenticated with broker at {host}:{port} over secure TLS."
        elif result_code in (4, 5):
            return False, "Bad Login: The broker rejected the pcagent username or password. Please verify credentials."
        elif result_code in (1, 2, 3):
            return False, f"Broker Protocol Error: Connection refused by broker (code {result_code})."
        else:
            return False, f"Broker Error: Connection failed with code {result_code}."
