#!/usr/bin/env python3
"""
Remote PC: PC Status Reporter Engine (pc_agent/reporter.py)
Monitors PC system vitals (CPU, RAM, uptime, RustDesk ID) and publishes a retained heartbeat
to remotepc/<device_id>/pc/status over secure TLS. Handles graceful shutdown LWT.
"""

import os
import sys
import time
import json
import socket
import signal
import logging
import argparse
import subprocess
from pathlib import Path
from typing import Optional, Dict, List

import psutil
import paho.mqtt.client as mqtt

try:
    from pc_agent.idle_guard import IdleGuard
except ImportError:
    try:
        from idle_guard import IdleGuard
    except ImportError:
        IdleGuard = None

# Possible credential and config discovery paths
CANDIDATE_SECRET_DIRS = [
    Path("C:/ProgramData/NexWake/secrets"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets",
    Path("C:/ProgramData/RemotePC/secrets"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets",
    Path(__file__).resolve().parent.parent / "secrets"
]

def get_all_candidate_secret_dirs() -> List[Path]:
    """Return all potential secrets directories, including user profiles in C:\\Users."""
    dirs = list(CANDIDATE_SECRET_DIRS)
    users_dir = Path("C:/Users")
    if users_dir.exists():
        try:
            for u in users_dir.iterdir():
                if u.is_dir() and u.name.lower() not in ["public", "default", "default user", "all users"]:
                    cand_nex = u / "AppData" / "Local" / "NexWake" / "secrets"
                    if cand_nex not in dirs:
                        dirs.append(cand_nex)
                    cand_rem = u / "AppData" / "Local" / "RemotePC" / "secrets"
                    if cand_rem not in dirs:
                        dirs.append(cand_rem)
        except Exception:
            pass
    return [d for d in dirs if d and str(d) != "."]

CANDIDATE_CONFIG_DIRS = [
    Path("C:/ProgramData/NexWake"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake",
    Path("C:/ProgramData/RemotePC"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC",
    Path(__file__).resolve().parent.parent
]

def is_watchdog_enabled() -> bool:
    """Check if watchdog service keeping is enabled in local_pc_config.json."""
    for d in CANDIDATE_CONFIG_DIRS:
        cfg = d / "local_pc_config.json"
        if cfg.exists():
            try:
                with open(cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return bool(data.get("keep_remote_service_running", True))
            except Exception:
                pass
    return True

def set_watchdog_enabled(enabled: bool, reason: str = ""):
    """Enable or disable watchdog service keeping in local_pc_config.json."""
    updated = False
    for d in CANDIDATE_CONFIG_DIRS:
        cfg = d / "local_pc_config.json"
        try:
            d.mkdir(parents=True, exist_ok=True)
            data = {}
            if cfg.exists():
                try:
                    with open(cfg, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    data = {}
            data["keep_remote_service_running"] = enabled
            if reason:
                data["last_watchdog_change_reason"] = reason
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            updated = True
            break
        except Exception:
            continue
    return updated

def record_repair_notice(action: str, detail: str):
    """Record an auto-repair notice for PC App to retrieve and display."""
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "timestamp": now_str,
        "action": action,
        "detail": detail,
        "acknowledged": False
    }
    for d in CANDIDATE_CONFIG_DIRS:
        target = d / "repair_notice.json"
        try:
            d.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            break
        except Exception:
            continue

def get_log_file() -> Path:
    """Return path to sanitized log file, testing for write access."""
    for base in CANDIDATE_CONFIG_DIRS:
        log_dir = base / "logs"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            candidate = log_dir / "pc_agent.log"
            # Ensure candidate is actually writable by the current process
            with open(candidate, "a", encoding="utf-8"):
                pass
            return candidate
        except Exception:
            continue
    fallback = Path(__file__).resolve().parent.parent / "pc_agent.log"
    return fallback

# Setup logging & Secret Sanitization
import re

class SecretFilter(logging.Filter):
    PATTERNS = [
        (re.compile(r'("?password"?\s*[:=]\s*")[^"]+(")', re.IGNORECASE), r'\1******\2'),
        (re.compile(r'("?pairing_key"?\s*[:=]\s*")[^"]+(")', re.IGNORECASE), r'\1******\2'),
        (re.compile(r'("?wifi_pass"?\s*[:=]\s*")[^"]+(")', re.IGNORECASE), r'\1******\2'),
        (re.compile(r'(password\s*[:=]\s*)[^\s,;]+', re.IGNORECASE), r'\1******'),
        (re.compile(r'(pairing_key\s*[:=]\s*)[^\s,;]+', re.IGNORECASE), r'\1******'),
        (re.compile(r'(wifi_pass\s*[:=]\s*)[^\s,;]+', re.IGNORECASE), r'\1******'),
        (re.compile(r'(--password\s+)[^\s]+', re.IGNORECASE), r'\1******'),
    ]
    def filter(self, record):
        try:
            if record.args:
                record.msg = record.msg % record.args
                record.args = None
        except Exception:
            pass
        if isinstance(record.msg, str):
            for pattern, repl in self.PATTERNS:
                record.msg = pattern.sub(repl, record.msg)
        return True

log_file = get_log_file()
file_h = logging.FileHandler(log_file, encoding="utf-8")
file_h.addFilter(SecretFilter())
stream_h = logging.StreamHandler(sys.stdout)
stream_h.addFilter(SecretFilter())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[file_h, stream_h]
)
logger = logging.getLogger("pc_agent")

def find_credentials_data(custom_path: Optional[str] = None) -> Optional[Dict]:
    """
    Locate credentials. Checks C:/ProgramData/RemotePC/secrets/agent_credentials.json
    first (which contains ONLY pcagent credentials), then falls back to broker_credentials.json.
    """
    if custom_path and Path(custom_path).exists():
        target = Path(custom_path)
        with open(target, "r", encoding="utf-8") as f:
            return json.load(f)

    for d in CANDIDATE_SECRET_DIRS:
        # Check isolated agent credentials first
        try:
            agent_cred = d / "agent_credentials.json"
            if agent_cred.exists():
                try:
                    with open(agent_cred, "r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception as e:
                    logger.warning("Failed to parse %s: %s", agent_cred, e)
        except (PermissionError, OSError):
            pass

        try:
            target = d / "broker_credentials.json"
            if target.exists():
                try:
                    with open(target, "r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception as e:
                    logger.warning("Failed to parse credentials from %s: %s", target, e)
        except (PermissionError, OSError):
            pass
    return None

def find_ca_cert_path(custom_path: Optional[str] = None) -> Optional[str]:
    """Locate ca.crt file."""
    if custom_path and Path(custom_path).exists():
        return str(Path(custom_path).resolve())

    for d in CANDIDATE_SECRET_DIRS:
        try:
            target = d / "ca.crt"
            if target.exists():
                return str(target.resolve())
        except (PermissionError, OSError):
            pass
    return None

def get_rustdesk_id() -> str:
    """
    Retrieve RustDesk ID. Checks:
    1. System service installation (C:/Program Files/RustDesk)
    2. User installation (%LOCALAPPDATA%/rustdesk)
    3. Cached local config
    Never returns passwords or credentials.
    """
    # 1. Try querying rustdesk.exe (checks system service first, then user install)
    rustdesk_candidates = [
        Path("C:/Program Files/RustDesk/rustdesk.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "rustdesk" / "rustdesk.exe"
    ]
    for exe in rustdesk_candidates:
        if exe.exists():
            try:
                res = subprocess.run(
                    [str(exe), "--get-id"],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                rd_id = res.stdout.strip()
                if rd_id and rd_id.isdigit():
                    save_cached_rustdesk_id(rd_id)
                    return rd_id
            except Exception:
                pass

    # 2. Try local config fallback
    for d in CANDIDATE_CONFIG_DIRS:
        cfg = d / "local_pc_config.json"
        if cfg.exists():
            try:
                with open(cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if data.get("rustdesk_id"):
                        return str(data["rustdesk_id"])
            except Exception:
                pass

    return "unknown"

def get_pw_version() -> Optional[int]:
    """
    Retrieve current RustDesk password version from protected secrets.
    Scans all candidate secret directories and returns the maximum version found.
    Never returns pairing keys or passwords.
    """
    highest_v = None
    for d in get_all_candidate_secret_dirs():
        try:
            target = d / "pairing_info.json"
            if target.exists():
                with open(target, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "pw_version" in data:
                        v = int(data["pw_version"])
                        if highest_v is None or v > highest_v:
                            highest_v = v
        except (PermissionError, OSError):
            continue
        except Exception:
            pass
    return highest_v

_single_instance_mutex = None

def acquire_single_instance_mutex(mutex_name: str = "Global\\RemotePC_Agent_SingleInstance_Mutex") -> bool:
    """
    Enforce single instance across the machine using a Windows named mutex.
    Returns True if mutex acquired (first instance), False if already running.
    """
    global _single_instance_mutex
    if sys.platform != "win32":
        return True

    import ctypes
    ERROR_ALREADY_EXISTS = 183
    kernel32 = ctypes.windll.kernel32

    # Try Global\\ first (works under SYSTEM/Admin), fall back to Local\\ if Global rejected
    for candidate in [mutex_name, mutex_name.replace("Global\\", "Local\\")]:
        handle = kernel32.CreateMutexW(None, True, candidate)
        if handle:
            err = kernel32.GetLastError()
            if err == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                return False
            _single_instance_mutex = handle
            return True
    return True

def release_single_instance_mutex():
    """Release the single-instance mutex on exit."""
    global _single_instance_mutex
    if sys.platform == "win32" and _single_instance_mutex:
        import ctypes
        ctypes.windll.kernel32.CloseHandle(_single_instance_mutex)
        _single_instance_mutex = None

def save_cached_rustdesk_id(rd_id: str):
    """Cache discovered RustDesk ID into local_pc_config.json."""
    for d in CANDIDATE_CONFIG_DIRS:
        cfg = d / "local_pc_config.json"
        if cfg.exists():
            try:
                with open(cfg, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["rustdesk_id"] = rd_id
                with open(cfg, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                return
            except Exception:
                pass

def update_heartbeat_state_file(data: dict):
    """
    Write non-secret heartbeat state file for local status evaluation (e.g. PC app).
    Stored in C:/ProgramData/RemotePC/heartbeat_state.json with fallback to local appdata.
    """
    candidate_paths = [
        Path("C:/ProgramData/NexWake/heartbeat_state.json"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "heartbeat_state.json",
        Path("C:/ProgramData/RemotePC/heartbeat_state.json"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "heartbeat_state.json"
    ]
    for p in candidate_paths:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            temp_p = p.with_suffix(".tmp")
            with open(temp_p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            temp_p.replace(p)
            return
        except Exception:
            continue

class PCStatusReporter:
    def __init__(self, host: str, port: int, ca_path: str, username: str, password: str,
                 device_id: str = "default", heartbeat_interval: int = 10, role: str = "service"):
        self.host = host
        self.port = port
        self.ca_path = ca_path
        self.username = username
        self.password = password
        self.device_id = device_id
        self.interval = heartbeat_interval
        self.role = role
        self.status_topic = f"nexwake/{self.device_id}/pc/status"
        self.cmd_topic = f"nexwake/{self.device_id}/cmd"
        self.idle_guard = IdleGuard(
            on_warning=self._on_idle_warning,
            on_shutdown=self._on_idle_shutdown
        ) if IdleGuard else None
        self.running = True
        self.hostname = socket.gethostname()
        self.rustdesk_id = get_rustdesk_id()
        self.seq = 0
        self.client: Optional[mqtt.Client] = None

    def _on_idle_warning(self, reason: str):
        payload = self.build_status_payload(state="idle_warning", reason=reason)
        if self.client:
            self.client.publish(self.status_topic, payload, qos=1, retain=True)

    def _on_idle_shutdown(self, reason: str):
        payload = self.build_status_payload(state="shutting_down", reason=reason)
        if self.client:
            self.client.publish(self.status_topic, payload, qos=1, retain=True)

    def on_message(self, client, userdata, msg):
        try:
            payload_str = msg.payload.decode("utf-8", errors="replace").strip()
            if payload_str == "keep_alive":
                if hasattr(self, "idle_guard") and self.idle_guard:
                    self.idle_guard.keep_alive()
                self.publish_heartbeat()
        except Exception as e:
            logger.warning("Error processing message: %s", e)

    def build_status_payload(self, state: str = "online", reason: Optional[str] = None,
                             cpu: Optional[float] = None, ram: Optional[float] = None,
                             uptime: Optional[int] = None) -> str:
        """Construct JSON status payload without any secrets."""
        now = int(time.time())
        try:
            boot_time = psutil.boot_time()
            if uptime is None:
                uptime = int(now - boot_time)
            if cpu is None:
                cpu = round(psutil.cpu_percent(interval=0.1), 1)
            if ram is None:
                ram = round(psutil.virtual_memory().percent, 1)
        except Exception:
            uptime = uptime or 0
            cpu = cpu or 0.0
            ram = ram or 0.0

        pw_version = get_pw_version()
        mac_addr = getattr(self, "_cached_mac", None)
        if not mac_addr:
            try:
                from pc_app.platforms.windows import WindowsWakeConfigurator
                ad = WindowsWakeConfigurator().get_primary_wired_adapter()
                if ad and ad.get("MacAddress"):
                    mac_addr = ad["MacAddress"]
                    self._cached_mac = mac_addr
            except Exception:
                pass
        if not mac_addr:
            try:
                from remotepc.core.wake_controller import get_primary_wired_mac
                mac_addr = get_primary_wired_mac()
                if mac_addr:
                    self._cached_mac = mac_addr
            except Exception:
                pass

        payload = {
            "state": state,
            "timestamp": now,
            "seq": self.seq,
            "hostname": self.hostname,
            "uptime_seconds": uptime,
            "cpu_percent": cpu,
            "ram_percent": ram,
            "rustdesk_id": self.rustdesk_id,
            "mac_address": mac_addr,
            "pc_mac": mac_addr
        }

        # Inspect local display helper state
        display_helper_status = "offline"
        sign_in_screen = False
        display_ready = True
        try:
            dsp_candidates = [
                Path(r"C:\ProgramData\NexWake\display_state.json"),
                Path(r"C:\ProgramData\RemotePC\display_state.json")
            ]
            for dsp in dsp_candidates:
                if dsp.exists():
                    with open(dsp, "r", encoding="utf-8") as f:
                        ds = json.load(f)
                    ts = ds.get("timestamp", 0)
                    if (now - ts) <= 20 and ds.get("helper_running"):
                        display_helper_status = "online"
                        sign_in_screen = bool(ds.get("is_locked") or ds.get("status") == "sign_in_screen")
                        display_ready = not sign_in_screen
                        break
        except Exception:
            pass

        payload["display_helper_status"] = display_helper_status
        payload["sign_in_screen"] = sign_in_screen
        payload["display_ready"] = display_ready

        if pw_version is not None:
            payload["pw_version"] = pw_version
        if reason:
            payload["reason"] = reason
        return json.dumps(payload)

    def on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            logger.info("Connected to broker at %s:%d as '%s'", self.host, self.port, self.username)
            try:
                client.subscribe([
                    (f"nexwake/{self.device_id}/cmd", 1),
                    (f"remotepc/{self.device_id}/cmd", 1)
                ])
            except Exception as e:
                logger.debug("Subscription error on connect: %s", e)
            # Publish initial online status
            self.publish_heartbeat()
        else:
            logger.warning("MQTT connection failed with code %d", rc)

    def on_disconnect(self, client, userdata, disconnect_flags, rc=None, properties=None):
        logger.info("Disconnected from MQTT broker (rc=%s)", rc)

    def ensure_rustdesk_service_running_and_synced(self):
        """
        Comprehensive RustDesk watchdog running under SYSTEM:
        1. Checks if RustDesk Windows service is installed; auto-installs if missing.
        2. Configures service startup mode to Automatic (start= auto) and failure auto-recovery.
        3. Starts the service if stopped or paused.
        4. Configures verification-method = 'use-permanent-password' in RustDesk configs.
        5. Synchronizes the HKDF-derived permanent password.
        """
        if sys.platform != "win32":
            return

        if not is_watchdog_enabled():
            return

        rd_candidates = [
            Path("C:/Program Files/RustDesk/rustdesk.exe"),
            Path("C:/Program Files (x86)/RustDesk/rustdesk.exe"),
        ]
        for d in get_all_candidate_secret_dirs():
            cand = d / "rustdesk.exe"
            if cand not in rd_candidates:
                rd_candidates.append(cand)

        rd_exe = next((c for c in rd_candidates if c.exists()), None)
        if not rd_exe:
            return

        # 1. Check if RustDesk Windows service is registered
        try:
            svc_check = subprocess.run(["sc.exe", "query", "RustDesk"], capture_output=True, text=True, timeout=5)
            svc_missing = (
                svc_check.returncode != 0
                or "1060" in svc_check.stderr
                or "does not exist" in (svc_check.stdout + svc_check.stderr).lower()
            )

            if svc_missing:
                logger.warning("RustDesk Windows Service is missing. Auto-installing service now...")
                inst_res = subprocess.run([str(rd_exe), "--install-service"], capture_output=True, text=True, timeout=10)
                logger.info("RustDesk --install-service output: %s", (inst_res.stdout + inst_res.stderr).strip())
                time.sleep(2)
                # Re-query
                svc_check = subprocess.run(["sc.exe", "queryex", "RustDesk"], capture_output=True, text=True, timeout=5)

            # Check if service is currently RUNNING
            svc_out = (svc_check.stdout + svc_check.stderr)
            if "RUNNING" not in svc_out.upper():
                exit_code = None
                for line in svc_out.splitlines():
                    if "WIN32_EXIT_CODE" in line:
                        parts = line.split(":", 1)
                        if len(parts) > 1:
                            raw_code = parts[1].strip().split()[0]
                            try:
                                exit_code = int(raw_code)
                            except Exception:
                                pass

                logged_on_users = []
                try:
                    logged_on_users = psutil.users()
                except Exception:
                    pass

                # If user cleanly stopped from tray (exit code 0 while user is logged on)
                if exit_code == 0 and logged_on_users:
                    logger.info("RustDesk service stopped cleanly by logged-on user. Pausing watchdog.")
                    set_watchdog_enabled(False, reason="Service was stopped from the RustDesk system tray.")
                    return

                # Otherwise abnormal crash or unattended boot stoppage -> restart and record notice
                logger.info("RustDesk Service is not running. Starting service via 'net start RustDesk'...")
                record_repair_notice(
                    "Restarted service",
                    "RustDesk remote access service was not running and has been automatically restarted."
                )
                start_res = subprocess.run(["net", "start", "RustDesk"], capture_output=True, text=True, timeout=10)
                logger.info("net start RustDesk result: %s", (start_res.stdout + start_res.stderr).strip())
                time.sleep(1)

            # 2. Ensure startup type is Automatic
            subprocess.run(["sc.exe", "config", "RustDesk", "start=", "auto"], capture_output=True, text=True, timeout=5)

            # 3. Configure recovery failure actions (restart on crash/exit)
            subprocess.run(
                ["sc.exe", "failure", "RustDesk", "reset=", "0", "actions=", "restart/5000/restart/5000/restart/5000"],
                capture_output=True, text=True, timeout=5
            )

        except Exception as e:
            logger.warning("Error during RustDesk service check/restart: %s", e)

        # 5. Enforce use-permanent-password policy in config files
        try:
            config_candidates = [
                Path("C:/Windows/System32/config/systemprofile/AppData/Roaming/RustDesk/config/RustDesk2.toml"),
                Path("C:/Windows/System32/config/systemprofile/AppData/Roaming/RustDesk/config/RustDesk.toml"),
                Path("C:/Windows/ServiceProfiles/LocalService/AppData/Roaming/RustDesk/config/RustDesk2.toml"),
                Path("C:/Windows/ServiceProfiles/LocalService/AppData/Roaming/RustDesk/config/RustDesk.toml"),
                Path("C:/ProgramData/RustDesk/config/RustDesk2.toml"),
                Path("C:/ProgramData/RustDesk/config/RustDesk.toml"),
            ]
            for cfg in config_candidates:
                if cfg.exists():
                    try:
                        content = cfg.read_text(encoding="utf-8")
                        if "verification-method" in content:
                            if 'verification-method = "use-permanent-password"' not in content:
                                content = re.sub(
                                    r'verification-method\s*=\s*["\'].*?["\']',
                                    'verification-method = "use-permanent-password"',
                                    content
                                )
                                cfg.write_text(content, encoding="utf-8")
                        else:
                            if "[options]" in content:
                                content = content.replace("[options]", '[options]\nverification-method = "use-permanent-password"')
                            else:
                                content += '\n[options]\nverification-method = "use-permanent-password"\n'
                            cfg.write_text(content, encoding="utf-8")
                    except Exception:
                        pass
        except Exception as e:
            logger.warning("Error enforcing permanent password config: %s", e)

        # 6. Synchronize password
        self.sync_rustdesk_password_if_needed()

    def sync_rustdesk_password_if_needed(self):
        r"""
        Ensure the local RustDesk Windows service has the current derived
        permanent password applied. Runs under SYSTEM, so no UAC prompt is needed.
        Scans all candidate secret directories, finds the highest pw_version,
        and auto-syncs into C:\ProgramData\RemotePC\secrets.
        """
        try:
            target_info = None
            highest_v = -1
            for d in get_all_candidate_secret_dirs():
                p = d / "pairing_info.json"
                if p.exists():
                    try:
                        with open(p, "r", encoding="utf-8") as f:
                            data = json.load(f)
                            if "pairing_key" in data and "pw_version" in data:
                                v = int(data["pw_version"])
                                if v > highest_v:
                                    highest_v = v
                                    target_info = data
                    except Exception:
                        continue
            if not target_info:
                return

            ver = int(target_info.get("pw_version", 1))

            # Auto-sync highest pairing info into C:\ProgramData\RemotePC\secrets
            progdata_pairing = Path(r"C:\ProgramData\RemotePC\secrets\pairing_info.json")
            try:
                progdata_pairing.parent.mkdir(parents=True, exist_ok=True)
                needs_update = True
                if progdata_pairing.exists():
                    with open(progdata_pairing, "r", encoding="utf-8") as pf:
                        p_data = json.load(pf)
                        if int(p_data.get("pw_version", 0)) >= ver:
                            needs_update = False
                if needs_update:
                    with open(progdata_pairing, "w", encoding="utf-8") as pf:
                        json.dump(target_info, pf, indent=2)
                    logger.info("Auto-synced pairing_info.json (v%d) into C:\\ProgramData\\RemotePC\\secrets", ver)
            except Exception as e:
                logger.warning("Could not sync pairing info to ProgramData: %s", e)

            if getattr(self, "_applied_pw_version", None) == ver:
                return

            pairing_key = target_info.get("pairing_key")
            if not pairing_key:
                return

            rd_candidates = [
                Path("C:/Program Files/RustDesk/rustdesk.exe"),
                Path("C:/Program Files (x86)/RustDesk/rustdesk.exe"),
            ]
            rd_exe = next((c for c in rd_candidates if c.exists()), None)
            if not rd_exe:
                return

            derive_fn = None
            try:
                from remotepc.core.pairing import derive_rustdesk_password as d_fn
                derive_fn = d_fn
            except ImportError:
                try:
                    from pairing import derive_rustdesk_password as d_fn
                    derive_fn = d_fn
                except ImportError:
                    pass

            if not derive_fn:
                return

            derived_pwd = derive_fn(pairing_key, ver)
            res = subprocess.run([str(rd_exe), "--password", derived_pwd], capture_output=True, text=True, timeout=10)
            out = (res.stdout + res.stderr).lower()
            if res.returncode == 0 and "privileges required" not in out:
                self._applied_pw_version = ver
                logger.info("Successfully applied RustDesk permanent password for version %d (as SYSTEM)", ver)
            else:
                logger.warning("RustDesk permanent password application returned: %s", out.strip())
        except Exception as e:
            logger.warning("sync_rustdesk_password_if_needed encountered: %s", e)

    def publish_heartbeat(self):
        """Publish retained online status message with current vitals."""
        if not self.client:
            return
        self.seq += 1
        now = int(time.time())
        try:
            boot_time = int(psutil.boot_time())
            uptime = int(now - boot_time)
            cpu = round(psutil.cpu_percent(interval=0.1), 1)
            ram = round(psutil.virtual_memory().percent, 1)
        except Exception:
            boot_time = 0
            uptime = 0
            cpu = 0.0
            ram = 0.0

        # Periodic service watchdog: check and restore RustDesk service if missing/stopped
        if self.seq % 3 == 0 or getattr(self, "_applied_pw_version", None) is None:
            self.ensure_rustdesk_service_running_and_synced()
        else:
            self.sync_rustdesk_password_if_needed()

        pw_version = get_pw_version()
        payload = self.build_status_payload(state="online", cpu=cpu, ram=ram, uptime=uptime)
        try:
            res = self.client.publish(self.status_topic, payload, qos=1, retain=True)
            res.wait_for_publish(timeout=3)
            logger.info("Heartbeat seq=%d published successfully: uptime=%ds cpu=%.1f%% ram=%.1f%% pw_v=%s",
                        self.seq, uptime, cpu, ram, pw_version)
            
            # Update local non-secret state file
            update_heartbeat_state_file({
                "timestamp": now,
                "boot_time": boot_time,
                "uptime_seconds": uptime,
                "status": "reporting",
                "seq": self.seq,
                "pid": os.getpid(),
                "device_id": self.device_id,
                "hostname": self.hostname,
                "rustdesk_id": self.rustdesk_id,
                "cpu_percent": cpu,
                "ram_percent": ram,
                "pw_version": pw_version
            })
        except Exception as e:
            logger.error("Failed to publish heartbeat seq=%d: %s", self.seq, e)

    def publish_offline(self, reason: str = "shutdown"):
        """Publish clean retained offline status on shutdown."""
        if not self.client:
            return
        payload = self.build_status_payload(state="offline", reason=reason)
        logger.info("Publishing clean offline message (reason: %s)...", reason)
        try:
            res = self.client.publish(self.status_topic, payload, qos=1, retain=True)
            res.wait_for_publish(timeout=3)
            logger.info("Clean offline message published successfully.")
        except Exception as e:
            logger.error("Failed to publish offline message: %s", e)

        update_heartbeat_state_file({
            "timestamp": int(time.time()),
            "status": "stopped",
            "reason": reason,
            "pid": os.getpid(),
            "device_id": self.device_id,
            "hostname": self.hostname
        })

    def stop(self, reason: str = "shutdown"):
        """Gracefully stop reporter."""
        self.running = False
        self.publish_offline(reason=reason)
        if self.client:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass

    def run(self):
        """Main service loop."""
        client_id = f"pcagent_{self.role}_{self.hostname}_{os.getpid()}"

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect

        # Set LWT (Last Will and Testament)
        lwt_payload = self.build_status_payload(state="offline", reason="unclean_disconnect")
        self.client.will_set(self.status_topic, lwt_payload, qos=1, retain=True)

        # Set TLS
        if self.ca_path and Path(self.ca_path).exists():
            self.client.tls_set(ca_certs=self.ca_path)
        else:
            logger.warning("No CA cert found; using system TLS certs")
            self.client.tls_set()

        try:
            self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        except Exception:
            pass

        self.client.username_pw_set(self.username, self.password)

        logger.info("Starting Remote PC Agent background service (%s) for device '%s'...", self.role, self.device_id)
        logger.info("MQTT Client ID: %s | RustDesk ID: %s | Interval: %ds | Target: %s:%d",
                    client_id, self.rustdesk_id, self.interval, self.host, self.port)

        connected = False
        try:
            logger.info("Attempting initial connection to MQTT broker at %s:%d...", self.host, self.port)
            self.client.connect(self.host, self.port, keepalive=15)
            connected = True
        except Exception as e:
            logger.warning("Initial broker connection failed: %s. Background loop will retry indefinitely.", e)

        self.client.loop_start()

        # Prime CPU percent measurement
        psutil.cpu_percent(interval=None)

        # Boot-time service watchdog: ensure RustDesk service is installed, running, and in sync
        self.ensure_rustdesk_service_running_and_synced()

        last_wall_time = time.time()
        reconnect_attempts = 0
        backoff_delay = 2

        while self.running:
            is_conn = False
            try:
                is_conn = self.client.is_connected()
            except Exception:
                is_conn = False

            if is_conn:
                reconnect_attempts = 0
                backoff_delay = 2
                try:
                    self.publish_heartbeat()
                except Exception as e:
                    logger.error("Error during heartbeat publication: %s", e)
            else:
                reconnect_attempts += 1
                logger.info("Broker not connected. Reconnection attempt %d to %s:%d...",
                            reconnect_attempts, self.host, self.port)
                try:
                    if connected:
                        self.client.reconnect()
                    else:
                        self.client.connect(self.host, self.port, keepalive=15)
                        connected = True
                    logger.info("Reconnect call succeeded; awaiting network loop confirmation...")
                except Exception as e:
                    logger.warning("Reconnection attempt %d failed: %s. Retrying in %ds...",
                                   reconnect_attempts, e, backoff_delay)
                    time.sleep(backoff_delay)
                    backoff_delay = min(backoff_delay * 2, 30)

            # Sleep in 1-second chunks for responsive shutdown and sleep detection
            for _ in range(self.interval):
                if not self.running:
                    break
                time.sleep(1)
                now_wall = time.time()
                elapsed_wall = now_wall - last_wall_time
                # If more than 4 seconds elapsed during a 1-second sleep, system resumed from sleep!
                if elapsed_wall > 4.0:
                    logger.info("System resumed from sleep (clock jumped by %.1fs). Reconnecting immediately...", elapsed_wall)
                    try:
                        if self.client:
                            self.client.reconnect()
                    except Exception as e:
                        logger.info("Immediate resume reconnect call: %s", e)
                    # Allow 1.5s for network adapter link re-establishment, then publish heartbeat immediately
                    time.sleep(1.5)
                    try:
                        self.publish_heartbeat()
                    except Exception:
                        pass
                    last_wall_time = time.time()
                    break
                last_wall_time = now_wall

        logger.info("PC Agent service stopped.")

def setup_shutdown_handlers(reporter: PCStatusReporter):
    """Register OS signal and console shutdown handlers."""
    def handle_signal(sig, frame):
        logger.info("Received signal %s; shutting down...", sig)
        reporter.stop(reason="signal")
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    if sys.platform == "win32":
        import ctypes
        import ctypes.wintypes

        CTRL_CLOSE_EVENT = 2
        CTRL_LOGOFF_EVENT = 5
        CTRL_SHUTDOWN_EVENT = 6

        PHANDLER = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.DWORD)

        def win_handler(event_type):
            # Ignore user logoff events in background service (Session 0)
            if event_type == CTRL_LOGOFF_EVENT:
                logger.info("Windows Console Event 5 (CTRL_LOGOFF_EVENT) ignored; service remains active.")
                return True

            if event_type in (CTRL_SHUTDOWN_EVENT, CTRL_CLOSE_EVENT):
                reason = "shutdown" if event_type == CTRL_SHUTDOWN_EVENT else "close"
                logger.info("Windows Console Event %d received. Graceful offline publish...", event_type)
                reporter.stop(reason=reason)
                return True
            return False

        global _win_handler_ref
        _win_handler_ref = PHANDLER(win_handler)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(_win_handler_ref, True)

def main():
    import atexit
    parser = argparse.ArgumentParser(description="Remote PC Agent: Background Status Reporter")
    parser.add_argument("--host", help="Broker host IP or domain")
    parser.add_argument("--port", type=int, default=None, help="Broker port (default: 8883)")
    parser.add_argument("--ca", help="Path to ca.crt")
    parser.add_argument("--creds", help="Path to broker_credentials.json")
    parser.add_argument("--device-id", default="default", help="Device ID (default: default)")
    parser.add_argument("--interval", type=int, default=10, help="Heartbeat interval in seconds (default: 10)")
    parser.add_argument("--role", default="service", choices=["service", "diag", "test"], help="Execution role")

    args = parser.parse_args()

    # Enforce single instance for service role
    if args.role == "service":
        if not acquire_single_instance_mutex():
            logger.info("Another instance of Remote PC Agent (service) is already running. Exiting cleanly.")
            sys.exit(0)
        atexit.register(release_single_instance_mutex)

    creds_data = find_credentials_data(args.creds)
    if not creds_data:
        logger.error("Broker credentials not found. Run M1/M2 setup first.")
        sys.exit(1)

    host = args.host or creds_data.get("host")
    port = args.port or creds_data.get("port", 8883)
    ca_path = find_ca_cert_path(args.ca)

    username = creds_data.get("username") or "pcagent"
    password = creds_data.get("password") or creds_data.get("users", {}).get("pcagent", {}).get("password", "")

    if not host or not password:
        logger.error("Missing pcagent username/password or broker host in credentials.")
        sys.exit(1)

    reporter = PCStatusReporter(
        host=host,
        port=port,
        ca_path=ca_path,
        username=username,
        password=password,
        device_id=args.device_id,
        heartbeat_interval=args.interval,
        role=args.role
    )

    setup_shutdown_handlers(reporter)
    reporter.run()

if __name__ == "__main__":
    main()
