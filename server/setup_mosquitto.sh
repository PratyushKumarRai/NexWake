#!/usr/bin/env bash
# ==============================================================================
# Remote PC: Mosquitto MQTT Broker Setup for Ubuntu Linux VPS
# Sized comfortably for lightweight instances (e.g., Hetzner, Oracle Cloud, Linode, 1 vCPU / 1 GB RAM).
# ==============================================================================
set -euo pipefail

echo "======================================================================"
echo " Starting Remote PC Mosquitto Server Setup"
echo "======================================================================"

# 1. Memory Safety: Ensure 1 GB swap file exists
echo "[1/7] Checking system memory and swap..."
if [ ! -f /swapfile ]; then
    echo "Creating 1 GB swap file for system stability..."
    fallocate -l 1G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=1024
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    if ! grep -q '/swapfile' /etc/fstab; then
        echo '/swapfile none swap sw 0 0' >> /etc/fstab
    fi
    echo "Swap file created successfully."
else
    echo "Swap file already exists."
fi

# 2. Update packages and install Mosquitto + OpenSSL + iptables tools
echo "[2/7] Installing Mosquitto, Mosquitto clients, and security utilities..."
DEBIAN_FRONTEND=noninteractive apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y \
    mosquitto \
    mosquitto-clients \
    openssl \
    curl \
    iptables-persistent \
    netfilter-persistent

# 3. Detect Public IP & Determine TLS Mode
echo "[3/7] Setting up TLS Certificates..."
MODE="private-ca"
DOMAIN=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --mode)
            MODE="$2"
            shift 2
            ;;
        --domain)
            DOMAIN="$2"
            shift 2
            ;;
        *)
            shift
            ;;
    esac
done

CERT_DIR="/etc/mosquitto/certs"
mkdir -p "$CERT_DIR"
chmod 700 "$CERT_DIR"

if [ "$MODE" == "lets-encrypt" ]; then
    if [ -z "$DOMAIN" ]; then
        echo "Error: --mode lets-encrypt requires --domain <your-domain.com>"
        exit 1
    fi
    echo "Configuring Let's Encrypt for domain: $DOMAIN..."
    DEBIAN_FRONTEND=noninteractive apt-get install -y certbot
    systemctl stop mosquitto || true
    certbot certonly --standalone --agree-tos --non-interactive -m admin@"$DOMAIN" -d "$DOMAIN"
    
    cp "/etc/letsencrypt/live/$DOMAIN/fullchain.pem" "$CERT_DIR/server.crt"
    cp "/etc/letsencrypt/live/$DOMAIN/privkey.pem" "$CERT_DIR/server.key"
    cp "/etc/letsencrypt/live/$DOMAIN/chain.pem" "$CERT_DIR/ca.crt"
    chmod 644 "$CERT_DIR/server.crt" "$CERT_DIR/ca.crt"
    chmod 600 "$CERT_DIR/server.key"
    chown -R mosquitto:mosquitto "$CERT_DIR"
else
    # Default: IP-based Private CA
    PUBLIC_IP=$(curl -s -4 https://ifconfig.me || curl -s -4 https://api.ipify.org)
    echo "Configuring IP-based Private CA for Public IP: $PUBLIC_IP"

    # Generate Root CA with full RFC 5280 KeyUsage extensions (required by OpenSSL 3.0+ and Python 3.13)
    cat <<EOF > "$CERT_DIR/openssl_ca.cnf"
[req]
distinguished_name = req_distinguished_name
prompt = no

[req_distinguished_name]
CN = NexWake-Root-CA
O = NexWake

[v3_ca]
basicConstraints = critical, CA:true
keyUsage = critical, digitalSignature, cRLSign, keyCertSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
EOF

    openssl req -new -x509 -days 3650 \
        -config "$CERT_DIR/openssl_ca.cnf" \
        -extensions v3_ca \
        -keyout "$CERT_DIR/ca.key" \
        -out "$CERT_DIR/ca.crt" \
        -nodes

    # Generate Server Key & CSR
    openssl genrsa -out "$CERT_DIR/server.key" 2048

    cat <<EOF > "$CERT_DIR/openssl_san.cnf"
[req]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
CN = $PUBLIC_IP
O = NexWake

[v3_req]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = @alt_names

[alt_names]
IP.1 = $PUBLIC_IP
EOF

    openssl req -new -key "$CERT_DIR/server.key" \
        -out "$CERT_DIR/server.csr" \
        -config "$CERT_DIR/openssl_san.cnf"

    # Sign Server Certificate with Root CA (valid for 5 years)
    openssl x509 -req -days 1825 \
        -in "$CERT_DIR/server.csr" \
        -CA "$CERT_DIR/ca.crt" \
        -CAkey "$CERT_DIR/ca.key" \
        -CAcreateserial \
        -out "$CERT_DIR/server.crt" \
        -extfile "$CERT_DIR/openssl_san.cnf" \
        -extensions v3_req

    # Securely delete ca.key, CSR, and temporary config immediately after signing
    rm -f "$CERT_DIR/ca.key" "$CERT_DIR/server.csr" "$CERT_DIR/openssl_san.cnf" "$CERT_DIR/openssl_ca.cnf" "$CERT_DIR/ca.srl"
    chmod 644 "$CERT_DIR/ca.crt" "$CERT_DIR/server.crt"
    chmod 600 "$CERT_DIR/server.key"
    chown -R mosquitto:mosquitto "$CERT_DIR"

    # Copy ca.crt to current directory and /tmp for easy retrieval by owner/SFTP
    cp "$CERT_DIR/ca.crt" ./ca.crt
    cp "$CERT_DIR/ca.crt" /tmp/ca.crt 2>/dev/null || true
    chmod 644 /tmp/ca.crt 2>/dev/null || true
    echo "Private CA certificate copied to ./ca.crt and /tmp/ca.crt"
    echo "Confirming ca.key deletion from server:"
    ls -la "$CERT_DIR"
fi

# 4. Generate Credentials for the 3 roles
echo "[4/7] Creating Mosquitto user accounts..."
PASSWD_FILE="/etc/mosquitto/passwd"
touch "$PASSWD_FILE"

gen_password() {
    openssl rand -base64 16 | tr -dc 'a-zA-Z0-9' | head -c 16
}

PASS_ESP32=$(gen_password)
PASS_PCAGENT=$(gen_password)
PASS_LAPTOP=$(gen_password)

mosquitto_passwd -b -c "$PASSWD_FILE" esp32 "$PASS_ESP32"
mosquitto_passwd -b "$PASSWD_FILE" pcagent "$PASS_PCAGENT"
mosquitto_passwd -b "$PASSWD_FILE" laptop "$PASS_LAPTOP"
chmod 600 "$PASSWD_FILE"
chown mosquitto:mosquitto "$PASSWD_FILE"

# 5. Create Mosquitto Topic ACLs
echo "[5/7] Configuring per-role Topic ACLs..."
ACL_FILE="/etc/mosquitto/acl"
cat << 'EOF' > "$ACL_FILE"
# ==============================================================================
# Remote PC: Topic Access Control List
# ==============================================================================

# Role: esp32
user esp32
topic read nexwake/+/cmd
topic write nexwake/+/esp/status
topic read remotepc/+/cmd
topic write remotepc/+/esp/status

# Role: pcagent
user pcagent
topic write nexwake/+/pc/status
topic write remotepc/+/pc/status

# Role: laptop
user laptop
topic write nexwake/+/cmd
topic read nexwake/+/esp/status
topic read nexwake/+/pc/status
topic write remotepc/+/cmd
topic read remotepc/+/esp/status
topic read remotepc/+/pc/status
EOF

chmod 644 "$ACL_FILE"
chown mosquitto:mosquitto "$ACL_FILE"

# 6. Configure Mosquitto Server
echo "[6/7] Writing Mosquitto server configuration..."
CONF_FILE="/etc/mosquitto/conf.d/remotepc.conf"
cat << EOF > "$CONF_FILE"
# Remote PC Listener Configuration
listener 8883
protocol mqtt

allow_anonymous false
password_file $PASSWD_FILE
acl_file $ACL_FILE

cafile $CERT_DIR/ca.crt
certfile $CERT_DIR/server.crt
keyfile $CERT_DIR/server.key
tls_version tlsv1.2
EOF

chmod 644 "$CONF_FILE"

# 7. Open Firewall Ports in Ubuntu iptables (cloud image default rules)
echo "[7/7] Opening port 8883 in host iptables firewall..."
if ! iptables -C INPUT -p tcp --dport 8883 -j ACCEPT 2>/dev/null; then
    # Insert before any default reject rules
    iptables -I INPUT 6 -p tcp --dport 8883 -m state --state NEW,ESTABLISHED -j ACCEPT || \
    iptables -I INPUT -p tcp --dport 8883 -j ACCEPT
    netfilter-persistent save || iptables-save > /etc/iptables/rules.v4
    echo "Port 8883 opened in iptables."
else
    echo "Port 8883 is already open in iptables."
fi

# Enable and restart Mosquitto
systemctl enable mosquitto
systemctl restart mosquitto

echo ""
echo "======================================================================"
echo " Mosquitto Setup Complete!"
echo "======================================================================"
echo "Broker Host (Public IP): ${PUBLIC_IP:-$DOMAIN}"
echo "Broker Port: 8883 (TLS)"
echo "TLS Mode: $MODE"
echo ""
echo "--- Generated Credentials ---"
echo "Role 'esp32'   : username=esp32   password=$PASS_ESP32"
echo "Role 'pcagent' : username=pcagent password=$PASS_PCAGENT"
echo "Role 'laptop'  : username=laptop  password=$PASS_LAPTOP"
echo "-----------------------------"
echo ""
echo "IMPORTANT: Ensure port 8883 (TCP) is opened in your cloud provider's"
echo "firewall / security group (e.g. Hetzner Cloud Firewall, Oracle Cloud VCN, AWS Security Group)!"
echo ""
echo "CA Certificate file: $PWD/ca.crt"
echo ""
echo "--- Memory & Swap Status ---"
free -m
echo ""
swapon --show
echo "======================================================================"
