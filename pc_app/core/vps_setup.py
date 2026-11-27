"""
NexWake: Automated Remote VPS Mosquitto Setup (pc_app/core/vps_setup.py)

Uses Paramiko SSH to securely configure a remote Linux VPS (Hetzner, DigitalOcean, etc.):
1. Connects via SSH with user-provided credentials (passwords held strictly in memory).
2. Uploads and executes server/setup_mosquitto.sh on the target VPS.
3. Streams execution progress to a callback.
4. Parses generated credentials from stdout.
5. Downloads the generated ca.crt securely over SFTP.
6. Returns the complete credential payload ready for host and pairing storage.
"""

import re
import os
import socket
import logging
from pathlib import Path
from typing import Optional, Callable, Dict, Any, Tuple

logger = logging.getLogger(__name__)

class VpsSetupError(Exception):
    """Custom exception with clear, user-facing error explanations."""
    pass


def parse_mosquitto_setup_output(stdout_text: str) -> Dict[str, Any]:
    """Parse generated passwords and host info from setup_mosquitto.sh stdout."""
    res = {
        "host": "",
        "port": 8883,
        "tls_mode": "ca",
        "users": {}
    }

    # Extract Host IP if present
    host_match = re.search(r"Broker Host \(Public IP\):\s*([^\r\n]+)", stdout_text)
    if host_match:
        res["host"] = host_match.group(1).strip()

    # Extract Role credentials
    # e.g.: Role 'pcagent' : username=pcagent password=xyz123
    roles = ["pcagent", "laptop", "esp32"]
    for role in roles:
        pattern = rf"Role\s*['\"]{role}['\"]\s*:\s*username=(\S+)\s+password=(\S+)"
        m = re.search(pattern, stdout_text)
        if m:
            res["users"][role] = {
                "username": m.group(1).strip(),
                "password": m.group(2).strip()
            }

    return res


def execute_vps_mosquitto_setup(
    host: str,
    port: int = 22,
    username: str = "root",
    password: Optional[str] = None,
    key_filename: Optional[str] = None,
    script_path: Optional[Path] = None,
    ca_dest_path: Optional[Path] = None,
    log_callback: Optional[Callable[[str], None]] = None
) -> Dict[str, Any]:
    """
    Execute setup_mosquitto.sh on remote host via SSH and SFTP download ca.crt.
    Never persists the SSH password to disk.
    """
    import paramiko

    def log(msg: str):
        if log_callback:
            log_callback(msg)
        logger.info("[VPS Setup] %s", msg)

    if not host:
        raise VpsSetupError("VPS IP address or hostname is required.")

    # Auto-discover SSH key from ~/.ssh/config or ~/.ssh/ if not explicitly provided
    if not key_filename:
        ssh_config_file = Path.home() / ".ssh" / "config"
        if ssh_config_file.exists():
            try:
                cfg = paramiko.SSHConfig()
                with open(ssh_config_file, "r", encoding="utf-8") as f:
                    cfg.parse(f)
                host_cfg = cfg.lookup(host)
                if host_cfg.get("identityfile"):
                    candidate = Path(os.path.expanduser(host_cfg["identityfile"][0]))
                    if candidate.exists():
                        key_filename = str(candidate)
                        if not username or username == "root":
                            username = host_cfg.get("user", username)
            except Exception:
                pass

    if not key_filename:
        ssh_dir = Path.home() / ".ssh"
        for candidate_name in ["id_server", "id_ed25519", "id_rsa"]:
            kf = ssh_dir / candidate_name
            if kf.exists():
                key_filename = str(kf)
                break

    if not password and not key_filename:
        raise VpsSetupError("SSH password or private key path is required.")

    if script_path is None or not script_path.exists():
        # Fallback to local server/setup_mosquitto.sh
        candidate = Path(__file__).resolve().parent.parent.parent / "server" / "setup_mosquitto.sh"
        if candidate.exists():
            script_path = candidate
        else:
            raise VpsSetupError(f"Setup script not found at {script_path}")

    log(f"Connecting to {username}@{host}:{port} via SSH...")

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    try:
        ssh.connect(
            hostname=host,
            port=port,
            username=username,
            password=password if password else None,
            key_filename=key_filename if key_filename else None,
            timeout=12.0,
            banner_timeout=15.0,
            auth_timeout=12.0
        )
    except paramiko.AuthenticationException:
        raise VpsSetupError(f"SSH authentication failed for user '{username}'. Please verify password or key.")
    except (socket.timeout, TimeoutError):
        raise VpsSetupError(f"Connection to {host}:{port} timed out. Verify IP and check that SSH port {port} is open in firewall.")
    except socket.error as e:
        raise VpsSetupError(f"Network error connecting to {host}:{port}: {e}")
    except Exception as e:
        raise VpsSetupError(f"SSH connection failed: {e}")

    try:
        log("Connected successfully to VPS.")
        log("Uploading setup_mosquitto.sh to remote /tmp/setup_mosquitto.sh...")

        sftp = ssh.open_sftp()
        try:
            remote_script = "/tmp/setup_mosquitto.sh"
            sftp.put(str(script_path), remote_script)
            # Make executable
            sftp.chmod(remote_script, 0o755)
            log("Upload complete. Executing setup script (this may take 1-2 minutes)...")
        finally:
            sftp.close()

        # Run script with non-interactive env (elevating with sudo if non-root)
        if username == "root":
            cmd = f"DEBIAN_FRONTEND=noninteractive bash /tmp/setup_mosquitto.sh {host}"
        else:
            escaped_pass = (password or "").replace("'", "'\\''")
            cmd = f"echo '{escaped_pass}' | sudo -S -p '' DEBIAN_FRONTEND=noninteractive bash /tmp/setup_mosquitto.sh {host}"
        stdin, stdout, stderr = ssh.exec_command(cmd, get_pty=True)

        full_output = []
        for line in iter(stdout.readline, ""):
            line_str = line.rstrip()
            if line_str:
                full_output.append(line_str)
                # Filter noise, report milestones
                if any(k in line_str for k in ["[1/7]", "[2/7]", "[3/7]", "[4/7]", "[5/7]", "[6/7]", "[7/7]", "Role '", "Complete!"]):
                    log(f"  {line_str}")

        exit_status = stdout.channel.recv_exit_status()
        output_text = "\n".join(full_output)

        if exit_status != 0:
            err_tail = "\n".join(full_output[-10:])
            raise VpsSetupError(f"Setup script exited with error code {exit_status}:\n{err_tail}")

        log("Mosquitto setup completed on VPS. Parsing credentials...")
        parsed_creds = parse_mosquitto_setup_output(output_text)
        if not parsed_creds.get("host"):
            parsed_creds["host"] = host

        if not parsed_creds.get("users", {}).get("pcagent"):
            raise VpsSetupError("Could not extract generated credentials from script output.")

        # Download ca.crt
        if ca_dest_path:
            log("Downloading ca.crt from VPS via SFTP...")
            ca_dest_path.parent.mkdir(parents=True, exist_ok=True)
            sftp = ssh.open_sftp()
            try:
                # Try standard locations
                remote_ca = "/etc/mosquitto/certs/ca.crt"
                sftp.get(remote_ca, str(ca_dest_path))
                log(f"Root CA saved successfully to {ca_dest_path}")
            except Exception as e:
                # Try fallback location
                try:
                    sftp.get("/tmp/ca.crt", str(ca_dest_path))
                    log(f"Root CA saved successfully to {ca_dest_path}")
                except Exception:
                    log(f"Warning: Could not automatically fetch ca.crt: {e}")
            finally:
                sftp.close()

        log("VPS Auto-Setup succeeded!")
        return parsed_creds

    finally:
        ssh.close()
