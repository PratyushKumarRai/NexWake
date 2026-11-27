# Remote PC: Mosquitto Broker Server (Milestone M1)

This directory contains the production Mosquitto setup script, access control definitions, and automated verification test suite for the cloud MQTT broker.

---

## 1. Cloud Architecture & Sizing

- **Target Instance**: Any standard Ubuntu/Debian Linux VPS (e.g., Hetzner Cloud, Oracle Cloud, Linode, DigitalOcean). Sized even for small 1 vCPU, 1 GB RAM instances.
- **Process Model**: Runs native `mosquitto` directly on the host (no Docker or heavy JVM/Erlang brokers) using ~10 MB RAM.
- **Swap Protection**: The setup script automatically creates and enables a **1 GB swap file** (`/swapfile`) with persistence in `/etc/fstab` to ensure zero out-of-memory kernel panics.

---

## 2. Server Installation Steps (Run Over SSH)

### Prerequisites (Cloud Provider Firewall)
In your cloud provider's web console or firewall settings (e.g., Hetzner Cloud Firewall, Oracle Cloud Security Lists, AWS Security Groups):
1. Navigate to your server's Firewall or Security Group rules.
2. Under Ingress rules, add an allow rule:
   - **Protocol**: `TCP`
   - **Port**: `8883`
   - **Source CIDR**: `0.0.0.0/0` (anywhere)
   - **Description**: `Remote PC Mosquitto TLS`

### Running the Setup Script on the Ubuntu VM
Connect to your cloud server via SSH and execute:

```bash
# 1. Download or copy setup_mosquitto.sh to the server
curl -O https://raw.githubusercontent.com/.../server/setup_mosquitto.sh
# (or paste the contents into setup_mosquitto.sh)

# 2. Make it executable
chmod +x setup_mosquitto.sh

# 3. Run as root (Default IP-based Private CA mode)
sudo ./setup_mosquitto.sh
```

*(Optional Domain Mode: If you own a domain pointed to your VPS, run `sudo ./setup_mosquitto.sh --mode lets-encrypt --domain yourdomain.com` instead).*

---

## 3. What the Script Configures

1. **Swap File**: Creates 1 GB swap file and logs `free -m`.
2. **Package Installation**: Installs `mosquitto`, `mosquitto-clients`, `openssl`, and `iptables-persistent`.
3. **TLS Certificates**:
   - In default Private CA mode: creates a 10-year Root CA (`ca.crt`, `ca.key`), issues a 5-year server certificate (`server.crt`, `server.key`) with an `IP SAN` entry matching your public IP, and copies `ca.crt` to `./ca.crt`.
4. **Per-Role Users & Passwords**:
   - `esp32`: Outbound wake receiver & status reporter.
   - `pcagent`: Status publisher.
   - `laptop`: Command issuer & dashboard status subscriber.
5. **Topic ACL Isolation** (`/etc/mosquitto/acl`):
   - `esp32` can only READ `remotepc/+/cmd` and WRITE `remotepc/+/esp/status`.
   - `pcagent` can only WRITE `remotepc/+/pc/status`.
   - `laptop` can WRITE `remotepc/+/cmd` and READ `remotepc/+/esp/status` & `remotepc/+/pc/status`.
6. **Firewall (iptables)**:
   - Injects an accept rule for TCP port 8883 into Ubuntu host iptables and persists it across reboots.

---

## 4. Acceptance Criteria Verification (`verify_broker.py`)

Once you run the script, it prints out the broker's public IP and generated passwords. You can verify all M1 acceptance criteria from your local machine using `verify_broker.py`:

```powershell
# From the project root with .venv active:
.\.venv\Scripts\python.exe server/verify_broker.py `
  --host <YOUR_VPS_PUBLIC_IP> `
  --port 8883 `
  --ca ca.crt `
  --pass-esp32 <ESP32_PASSWORD> `
  --pass-pcagent <PCAGENT_PASSWORD> `
  --pass-laptop <LAPTOP_PASSWORD>
```

### Verification Checks:
1. **Bad Certificate Test**: Confirms an untrusted connection is rejected (`SSL: CERTIFICATE_VERIFY_FAILED`).
2. **Unauthorized User Test**: Confirms connection without valid username/password is refused.
3. **Topic ACL Enforcement**: Confirms `laptop` can publish `wake` to `remotepc/test/cmd`, while unauthorized publications (e.g. `esp32` publishing to `cmd`) are blocked by the broker.
