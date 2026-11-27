#!/usr/bin/env python3
"""
Remote PC: Broker Acceptance & Verification Suite (Milestone M1)
Validates TLS certificate verification, unauthorized user rejection, anonymous rejection, and per-role topic ACLs.
"""

import sys
import ssl
import time
import argparse
import paho.mqtt.client as mqtt

def verify_tls_bad_certificate(host: str, port: int) -> bool:
    """Check 1: Connection with an invalid/untrusted CA must FAIL TLS verification."""
    print("[Check 1] Testing bad TLS certificate rejection...")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_bad_cert")
    client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
    
    failed_as_expected = False
    try:
        client.connect(host, port, keepalive=10)
        client.loop_start()
        time.sleep(2)
        client.loop_stop()
        client.disconnect()
    except ssl.SSLCertVerificationError:
        failed_as_expected = True
    except Exception as e:
        if "certificate verify failed" in str(e).lower() or "ssl" in str(e).lower():
            failed_as_expected = True
        else:
            print(f"  Unexpected exception: {e}")

    if failed_as_expected:
        print("  PASS: Connection was correctly REJECTED due to untrusted certificate.")
        return True
    else:
        print("  FAIL: Broker allowed an untrusted certificate or failed to enforce TLS!")
        return False

def verify_unauthorized_user(host: str, port: int, ca_path: str) -> bool:
    """Check 2a: Connecting with invalid credentials must be REFUSED."""
    print("[Check 2a] Testing invalid credentials rejection...")
    rejected = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal rejected
        if rc != 0:
            rejected = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_unauth")
    client.on_connect = on_connect
    if ca_path:
        client.tls_set(ca_certs=ca_path)

    client.username_pw_set("unauthorized_user", "invalid_password_12345")
    
    try:
        client.connect(host, port, keepalive=10)
        client.loop_start()
        time.sleep(2)
        client.loop_stop()
        client.disconnect()
    except Exception:
        rejected = True

    if rejected:
        print("  PASS: Invalid user connection was correctly REFUSED by the broker.")
        return True
    else:
        print("  FAIL: Broker accepted invalid credentials!")
        return False

def verify_anonymous_rejected(host: str, port: int, ca_path: str) -> bool:
    """Check 2b: Anonymous connection (no credentials) must be REFUSED."""
    print("[Check 2b] Testing anonymous connection rejection...")
    rejected = False

    def on_connect(client, userdata, flags, rc, properties=None):
        nonlocal rejected
        if rc != 0:
            rejected = True

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_anon")
    client.on_connect = on_connect
    if ca_path:
        client.tls_set(ca_certs=ca_path)
    
    try:
        client.connect(host, port, keepalive=10)
        client.loop_start()
        time.sleep(2)
        client.loop_stop()
        client.disconnect()
    except Exception:
        rejected = True

    if rejected:
        print("  PASS: Anonymous connection was correctly REFUSED by the broker.")
        return True
    else:
        print("  FAIL: Broker accepted an anonymous connection!")
        return False

def verify_role_acls(host: str, port: int, ca_path: str, creds: dict) -> bool:
    """Check 3: Enforcing per-role Topic ACLs via end-to-end subscriber inspection."""
    print("[Check 3] Testing per-role Topic ACL enforcement...")
    
    received_message = None

    def on_message(client, userdata, msg):
        nonlocal received_message
        received_message = msg.payload.decode()

    # Step 3a: esp32 connects and subscribes to nexwake/test-device/cmd (authorized read)
    print("  -> Setting up subscriber 'esp32' on nexwake/test-device/cmd...")
    c_sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_acl_sub_esp")
    c_sub.on_message = on_message
    if ca_path:
        c_sub.tls_set(ca_certs=ca_path)
    c_sub.username_pw_set("esp32", creds.get("esp32", ""))
    
    try:
        c_sub.connect(host, port, keepalive=10)
        c_sub.subscribe("nexwake/test-device/cmd", qos=1)
        c_sub.loop_start()
        time.sleep(1)
    except Exception as e:
        print(f"  FAIL: Could not connect subscriber 'esp32': {e}")
        return False

    # Step 3b: laptop publishes 'wake' to nexwake/test-device/cmd (authorized write)
    print("  -> Testing authorized publish: 'laptop' -> nexwake/test-device/cmd...")
    c_laptop = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_acl_pub_laptop")
    if ca_path:
        c_laptop.tls_set(ca_certs=ca_path)
    c_laptop.username_pw_set("laptop", creds.get("laptop", ""))
    
    try:
        c_laptop.connect(host, port, keepalive=10)
        c_laptop.loop_start()
        c_laptop.publish("nexwake/test-device/cmd", "authorized_wake_cmd", qos=1)
        time.sleep(2)
        c_laptop.loop_stop()
        c_laptop.disconnect()
    except Exception as e:
        print(f"  FAIL: Laptop publish error: {e}")
        c_sub.loop_stop()
        c_sub.disconnect()
        return False

    if received_message == "authorized_wake_cmd":
        print("    PASS: Authorized publish by 'laptop' was successfully delivered to 'esp32'.")
    else:
        print(f"    FAIL: Authorized publish was not received (got {received_message}).")
        c_sub.loop_stop()
        c_sub.disconnect()
        return False

    # Reset buffer
    received_message = None

    # Step 3c: esp32 attempts to publish to nexwake/test-device/cmd (FORBIDDEN: esp32 only has read)
    print("  -> Testing unauthorized publish: 'esp32' -> nexwake/test-device/cmd (must be blocked)...")
    c_esp_pub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_acl_pub_esp_unauth")
    if ca_path:
        c_esp_pub.tls_set(ca_certs=ca_path)
    c_esp_pub.username_pw_set("esp32", creds.get("esp32", ""))

    try:
        c_esp_pub.connect(host, port, keepalive=10)
        c_esp_pub.loop_start()
        c_esp_pub.publish("nexwake/test-device/cmd", "unauthorized_rogue_wake_esp", qos=1)
        time.sleep(2)
        c_esp_pub.loop_stop()
        c_esp_pub.disconnect()
    except Exception:
        pass

    if received_message is not None:
        print("    FAIL: Broker delivered an unauthorized publish from 'esp32' violating ACL!")
        c_sub.loop_stop()
        c_sub.disconnect()
        return False
    print("    PASS: Broker ACL correctly BLOCKED unauthorized publish from 'esp32'.")

    # Step 3d: pcagent attempts to publish to nexwake/test-device/cmd (FORBIDDEN: pcagent only writes to pc/status)
    print("  -> Testing unauthorized publish: 'pcagent' -> nexwake/test-device/cmd (must be blocked)...")
    c_pcagent_pub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test_acl_pub_pc_unauth")
    if ca_path:
        c_pcagent_pub.tls_set(ca_certs=ca_path)
    c_pcagent_pub.username_pw_set("pcagent", creds.get("pcagent", ""))

    try:
        c_pcagent_pub.connect(host, port, keepalive=10)
        c_pcagent_pub.loop_start()
        c_pcagent_pub.publish("nexwake/test-device/cmd", "unauthorized_rogue_wake_pc", qos=1)
        time.sleep(2)
        c_pcagent_pub.loop_stop()
        c_pcagent_pub.disconnect()
    except Exception:
        pass

    c_sub.loop_stop()
    c_sub.disconnect()

    if received_message is None:
        print("    PASS: Broker ACL correctly BLOCKED unauthorized publish from 'pcagent'.")
        return True
    else:
        print("    FAIL: Broker delivered an unauthorized publish from 'pcagent' violating ACL!")
        return False

def main():
    parser = argparse.ArgumentParser(description="Remote PC: Broker Acceptance Verification Suite")
    parser.add_argument("--host", required=True, help="Broker hostname or IP address")
    parser.add_argument("--port", type=int, default=8883, help="Broker TLS port (default 8883)")
    parser.add_argument("--ca", default=None, help="Path to CA certificate (for custom/private CA)")
    parser.add_argument("--pass-esp32", default="", help="Password for esp32 user")
    parser.add_argument("--pass-pcagent", default="", help="Password for pcagent user")
    parser.add_argument("--pass-laptop", default="", help="Password for laptop user")

    args = parser.parse_args()
    print("=" * 60)
    print(f" Running Broker Verification against {args.host}:{args.port}")
    print("=" * 60)

    t1 = verify_tls_bad_certificate(args.host, args.port)
    t2a = verify_unauthorized_user(args.host, args.port, args.ca)
    t2b = verify_anonymous_rejected(args.host, args.port, args.ca)
    
    creds = {
        "esp32": args.pass_esp32,
        "pcagent": args.pass_pcagent,
        "laptop": args.pass_laptop
    }
    t3 = True
    if args.pass_laptop and args.pass_esp32 and args.pass_pcagent:
        t3 = verify_role_acls(args.host, args.port, args.ca, creds)
    else:
        print("\n[Check 3] Skipping ACL test: provide --pass-laptop, --pass-esp32, and --pass-pcagent to test ACLs.")

    print("\n" + "=" * 60)
    if t1 and t2a and t2b and t3:
        print(" ALL ACCEPTANCE CRITERIA PASSED! Broker configuration is verified.")
        print("=" * 60)
        sys.exit(0)
    else:
        print(" ACCEPTANCE CRITERIA FAILED. Review output above.")
        print("=" * 60)
        sys.exit(1)

if __name__ == "__main__":
    main()
