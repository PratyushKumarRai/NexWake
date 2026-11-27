---
name: mqtt-security
description: >-
  Rules, standards, and patterns for MQTT topic naming, authentication,
  access control lists (ACLs), TLS encryption modes, broker-agnostic configs, and LWT.
---

# MQTT Security & Broker-Agnostic Architecture

This skill defines the MQTT architecture, topic hierarchy, TLS modes, and broker-agnostic credential rules for Remote PC.

## 1. Fixed Topic Hierarchy

All topics must strictly follow this scheme:
- `remotepc/<device_id>/cmd`
  - Direction: Laptop -> ESP32
  - Payload: Plain string `wake`
  - Retain: `False`, QoS: 1
- `remotepc/<device_id>/esp/status`
  - Direction: ESP32 -> Laptop / All
  - Payload: `online` | `offline` | `wake_sent`
  - Retain: `True` (for online/offline states), QoS: 1
  - Last-Will: Payload `offline`, retain: `True`, QoS: 1
- `remotepc/<device_id>/pc/status`
  - Direction: PC Agent -> Laptop / All
  - Payload: JSON document (schema below)
  - Retain: `True`, QoS: 1
  - Last-Will: JSON payload with `"state": "offline"`, retain: `True`, QoS: 1

### PC Status JSON Schema
```json
{
  "state": "online",
  "cpu_percent": 12.5,
  "ram_percent": 45.2,
  "uptime_seconds": 12040,
  "rustdesk_id": "123456789",
  "timestamp": 1710000000
}
```
*(Notice: RustDesk permanent passwords NEVER travel over MQTT. Only the public host ID is transmitted).*

---

## 2. Broker-Agnostic Configuration

The application must support any standard MQTT v3.1.1/v5 broker (self-hosted Mosquitto, HiveMQ, EMQX Cloud, AWS IoT Core, CloudMQTT):
- **Connection parameters**: `host`, `port`, `username`, `password`, `tls_mode`.
- **TLS Modes**:
  1. `system`: Uses OS trusted root CAs (standard for public domains with Let's Encrypt / DigiCert).
  2. `custom_ca`: Path to a custom CA certificate (for IP-based private CA setups).
  3. `fingerprint`: SHA-256 certificate fingerprint pinning.
  4. `insecure_skip_verify`: Explicit testing mode only, flagged with prominent security warnings.
- **Per-Role vs Single-Credential Handling**:
  - *Recommended mode*: Separate users (`esp32`, `pcagent`, `laptop`) with Mosquitto ACLs.
  - *Single-credential mode*: If the broker or hosting plan only provides one shared username/password, the apps must function cleanly while logging/displaying an explicit warning:
    > "Warning: Running with single shared MQTT credential. Topic ACL isolation is disabled."

---

## 3. Mosquitto ACL Definitions (Recommended Setup)

When self-hosting on your cloud server (e.g. Hetzner, Oracle, or any Linux VPS):
```text
# User: esp32
user esp32
topic read remotepc/+/cmd
topic write remotepc/+/esp/status

# User: pcagent
user pcagent
topic write remotepc/+/pc/status

# User: laptop
user laptop
topic write remotepc/+/cmd
topic read remotepc/+/esp/status
topic read remotepc/+/pc/status
```

---

## 4. Freshness and Last-Will & Testament (LWT)

- Every `pc/status` heartbeat includes a timestamp and uptime.
- The Laptop Dashboard evaluates freshness: if `pc/status` claims `online` but the heartbeat is older than the configured timeout (e.g. 60s), the UI displays **Not responding**.
- On graceful PC shutdown, the PC Agent flushes a clean `{"state": "offline"}` payload.
- On sudden power cut or crash, the broker delivers the pre-configured LWT payload `{"state": "offline"}`.
