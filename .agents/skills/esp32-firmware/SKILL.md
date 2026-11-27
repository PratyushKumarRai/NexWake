---
name: esp32-firmware
description: >-
  Firmware standards, Wake-on-LAN dynamic broadcast, automated esptool flashing,
  serial runtime provisioning, driver detection, and non-blocking MQTT state machine for ESP32.
---

# ESP32 Firmware & Automated Provisioning Guidelines

This skill covers firmware compilation, Wake-on-LAN generation, and automated end-user board provisioning.

## 1. Automated Wizard Provisioning Flow (PC Agent)

End users must not be required to install Arduino IDE or compile code. The PC Agent setup wizard automates the entire process:

```mermaid
flowchart TD
    Detect["1. Detect Board via PySerial<br/>(Vendor & Product ID)"] --> DriverCheck{"2. Driver installed?<br/>(Valid COM Port)"}
    DriverCheck -- "No / Missing" --> OfferDriver["Prompt User: Download & run<br/>official chipmaker installer (CH340/CP210x)"]
    OfferDriver --> DriverCheck
    DriverCheck -- "Yes" --> FlashBin["3. Flash prebuilt firmware.bin<br/>using esptool.py subprocess"]
    FlashBin -- "Sync error" --> BootHint["Show visual hint:<br/>Hold BOOT button, retry flash"]
    FlashBin -- "Success" --> SerialProv["4. Send Serial Config (Improv-style)<br/>SSID, Wi-Fi Password, Broker, PC MAC"]
    SerialProv --> MqttWait["5. Wait for MQTT status<br/>remotepc/device/esp/status = online"]
    MqttWait --> Success["6. Indicator turns Green: ESP32 Ready"]
```

### Serial Provisioning Protocol (Improv-style)
- Prebuilt `.bin` contains zero credentials.
- After flashing, the PC Agent opens the serial port (115200 baud) and exchanges a JSON or framed configuration command:
  ```json
  {"cmd": "provision", "wifi_ssid": "HomeNet", "wifi_pass": "secret", "broker_host": "x.x.x.x", "broker_port": 8883, "username": "esp32", "password": "...", "pc_mac": "00:11:22:33:44:55"}
  ```
- The ESP32 parses this message and stores credentials permanently in NVS (Non-Volatile Storage / `Preferences.h`).

---

## 2. Dynamic Subnet Broadcast Wake-on-LAN

Never hardcode `255.255.255.255`. Dynamically calculate the broadcast address from the assigned IP and Subnet Mask:

```cpp
IPAddress calculateBroadcast(IPAddress ip, IPAddress subnet) {
    IPAddress broadcast;
    for (int i = 0; i < 4; i++) {
        broadcast[i] = ip[i] | (~subnet[i]);
    }
    return broadcast;
}
```

### Magic Packet Construction
- 6 bytes of `0xFF`.
- Target MAC address repeated 16 times (total 102 bytes).
- Transmit to UDP port 9 and port 7, 3 times spaced by 100ms.
- Immediately publish `wake_sent` to `remotepc/<device_id>/esp/status`.

---

## 3. Development vs End-User Distribution

- **Developers**: Build firmware using Arduino CLI or PlatformIO:
  ```bash
  arduino-cli compile --fqbn esp32:esp32:esp32 firmware/
  ```
- **End-User Distribution**: The compiled `.bin` file is packaged into `firmware/bin/firmware.bin` and flashed by `esptool` via the wizard.
