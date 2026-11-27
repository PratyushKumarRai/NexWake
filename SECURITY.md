# Security Policy & Threat Model

## 1. Threat Model

The Remote PC system operates across public cloud networks, home Wi-Fi networks, and local desktop operating systems. The threat model is designed around the following boundaries:

### Assets & Protection Goals
- **PC Power State**: Only authorized laptops may trigger Wake-on-LAN commands.
- **Remote Desktop Access**: RustDesk access credentials must remain strictly confidential between the target PC and the authenticated laptop.
- **Home Network Secrets**: Local Wi-Fi SSIDs and passwords must never leave the local machine or be transmitted over MQTT.
- **Server Infrastructure**: The public MQTT broker must resist unauthorized access and resource exhaustion.

### Threat Mitigations
1. **Network Eavesdropping & Tampering**:
   - Mandatory TLS on port 8883 for all MQTT communications.
   - All clients verify certificates against trusted root CAs or pinned certificates.
   - Clear warning logged if unverified testing mode is engaged.
2. **Credential Transit Isolation**:
   - RustDesk passwords **never** travel over MQTT or enter log files.
   - The PC Agent generates a cryptographically strong permanent password displayed once locally.
   - The Laptop Dashboard stores this password in the local operating system's credential store (`keyring`).
3. **Broker Authorization & Topic Segregation**:
   - Mosquitto disables anonymous access (`allow_anonymous false`).
   - Strict ACLs prevent the ESP32 or PC Agent from subscribing to unauthorized commands.
4. **Local Hardware & Serial Safety**:
   - Wi-Fi credentials and broker secrets are provisioned directly to the ESP32 over a physical USB serial connection using an Improv-style protocol.
   - No credentials are baked into compiled `.bin` firmware artifacts.

---

## 2. Reporting a Vulnerability

If you discover a security vulnerability, please do not open a public issue. Contact the repository maintainers directly with a description of the vulnerability and reproduction steps.
