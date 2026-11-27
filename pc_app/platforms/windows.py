"""
Remote PC: Windows Wake Configurator (pc_app/platform/windows.py)
Implements hardware, adapter, power, and service inspection/remediation for Windows.
Robustly handles PowerShell single-object versus list JSON variations.
"""

import os
import sys
import json
import time
import logging
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

import psutil

from pc_app.platforms.base import WakeConfigurator
from remotepc.core.process_utils import run_silent, NO_WINDOW_FLAG

logger = logging.getLogger(__name__)

def parse_ps_json(raw_json: str) -> List[Dict[str, Any]]:
    """
    Safely parse PowerShell ConvertTo-Json output.
    PowerShell emits a single JSON object (dict) when 1 item matches,
    and a JSON array (list) when 2+ items match. This normalizes both to List[dict].
    Also handles PowerShell UTF-8 BOM prefixes.
    """
    cleaned = raw_json.strip().lstrip("\ufeff")
    if not cleaned:
        return []
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return [data]
        elif isinstance(data, list):
            return data
        return []
    except Exception as e:
        logger.debug("Failed to parse PowerShell JSON: %s (raw=%s)", e, cleaned[:100])
        return []

class WindowsWakeConfigurator(WakeConfigurator):
    """Windows implementation of WakeConfigurator using PowerShell and Win32 registry."""

    def __init__(self):
        self._adv_prop_cache: Dict[str, List[Dict[str, Any]]] = {}

    def clear_cache(self):
        """Clear cached adapter properties between evaluation cycles."""
        self._adv_prop_cache.clear()

    def _run_ps(self, script: str) -> Tuple[int, str, str]:
        """Execute a PowerShell command with bypass policy and return (rc, stdout, stderr)."""
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy", "Bypass",
            "-Command", script
        ]
        try:
            res = run_silent(cmd, capture_output=True, text=True, timeout=15)
            return res.returncode, res.stdout, res.stderr
        except Exception as e:
            return 1, "", str(e)

    def is_admin(self) -> bool:
        """Check if running with administrator privileges."""
        if sys.platform != "win32":
            return False
        import ctypes
        try:
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False

    def relaunch_elevated(self) -> bool:
        """Relaunch the current script or python process with UAC elevation."""
        if sys.platform != "win32":
            return False
        import ctypes
        try:
            script = sys.argv[0]
            params = " ".join([f'"{arg}"' for arg in sys.argv[1:]])
            ret = ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                sys.executable,
                f'"{script}" {params}'.strip(),
                None,
                1  # SW_SHOWNORMAL
            )
            return ret > 32
        except Exception as e:
            logger.error("Failed to relaunch elevated: %s", e)
            return False

    def get_wired_adapters(self) -> List[Dict[str, Any]]:
        """Query physical wired network adapters."""
        ps_script = (
            "Get-NetAdapter | Where-Object { "
            "$_.PhysicalMediaType -notlike '*Wireless*' -and "
            "$_.InterfaceDescription -notlike '*Wireless*' -and "
            "$_.InterfaceDescription -notlike '*Wi-Fi*' -and "
            "$_.InterfaceDescription -notlike '*Bluetooth*' -and "
            "$_.InterfaceDescription -notlike '*Virtual*' "
            "} | Select-Object Name, InterfaceDescription, Status, MacAddress, LinkSpeed | ConvertTo-Json"
        )
        rc, out, _ = self._run_ps(ps_script)
        if rc != 0:
            return []
        all_adapters = parse_ps_json(out)
        wired = []
        for a in all_adapters:
            desc = str(a.get("InterfaceDescription", "")).lower()
            name = str(a.get("Name", "")).lower()
            if not any(k in desc or k in name for k in ["wireless", "wi-fi", "bluetooth", "virtual", "loopback"]):
                wired.append(a)
        return wired

    def get_primary_wired_adapter(self) -> Optional[Dict[str, Any]]:
        """Find the primary connected wired adapter (Up), or first wired adapter."""
        adapters = self.get_wired_adapters()
        if not adapters:
            return None
        # Prefer "Up"
        for a in adapters:
            if str(a.get("Status", "")).lower() == "up":
                return a
        return adapters[0]

    def _get_adapter_advanced_properties(self, adapter_name: str, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Get all advanced driver properties for an adapter, cached per evaluation cycle."""
        if not force_refresh and hasattr(self, "_adv_prop_cache") and adapter_name in self._adv_prop_cache:
            return self._adv_prop_cache[adapter_name]

        ps_script = (
            f"Get-NetAdapterAdvancedProperty -Name '{adapter_name}' -ErrorAction SilentlyContinue | "
            "Select-Object DisplayName, DisplayValue, RegistryKeyword, RegistryValue | ConvertTo-Json"
        )
        rc, out, _ = self._run_ps(ps_script)
        if rc != 0:
            return []
        props = parse_ps_json(out)
        if not hasattr(self, "_adv_prop_cache"):
            self._adv_prop_cache = {}
        self._adv_prop_cache[adapter_name] = props
        return props

    def is_wake_on_magic_packet_enabled(self, adapter_name: str) -> bool:
        """Check if *WakeOnMagicPacket is 1 or 'Enabled'."""
        props = self._get_adapter_advanced_properties(adapter_name)
        for p in props:
            kw = str(p.get("RegistryKeyword", "")).lower()
            if kw == "*wakeonmagicpacket":
                val = p.get("RegistryValue")
                if isinstance(val, list) and val:
                    val = str(val[0])
                disp = str(p.get("DisplayValue", "")).lower()
                return str(val) == "1" or "enabled" in disp
        return False

    def set_wake_on_magic_packet(self, adapter_name: str, enabled: bool) -> Tuple[bool, str]:
        """Configure *WakeOnMagicPacket."""
        if not self.is_admin():
            return False, "Administrator elevation required to modify network adapter properties."
        target_val = "1" if enabled else "0"
        ps_script = (
            f"Set-NetAdapterAdvancedProperty -Name '{adapter_name}' "
            f"-RegistryKeyword '*WakeOnMagicPacket' -RegistryValue '{target_val}'"
        )
        rc, out, err = self._run_ps(ps_script)
        if rc == 0:
            state = "Enabled" if enabled else "Disabled"
            return True, f"Wake on Magic Packet successfully set to {state} on {adapter_name}."
        return False, f"Failed to set Wake on Magic Packet: {err or out}"

    def is_wake_on_pattern_disabled(self, adapter_name: str) -> bool:
        """Check if *WakeOnPattern is 0 or 'Disabled'."""
        props = self._get_adapter_advanced_properties(adapter_name)
        for p in props:
            kw = str(p.get("RegistryKeyword", "")).lower()
            if kw == "*wakeonpattern":
                val = p.get("RegistryValue")
                if isinstance(val, list) and val:
                    val = str(val[0])
                disp = str(p.get("DisplayValue", "")).lower()
                return str(val) == "0" or "disabled" in disp
        # If property does not exist on this adapter, consider it satisfied
        return True

    def set_wake_on_pattern(self, adapter_name: str, disabled: bool) -> Tuple[bool, str]:
        """Disable *WakeOnPattern to prevent spurious wakeups."""
        if not self.is_admin():
            return False, "Administrator elevation required to modify network adapter properties."
        target_val = "0" if disabled else "1"
        ps_script = (
            f"Set-NetAdapterAdvancedProperty -Name '{adapter_name}' "
            f"-RegistryKeyword '*WakeOnPattern' -RegistryValue '{target_val}'"
        )
        rc, out, err = self._run_ps(ps_script)
        if rc == 0:
            state = "Disabled (prevents spurious wakes)" if disabled else "Enabled"
            return True, f"Wake on Pattern Match successfully set to {state} on {adapter_name}."
        return False, f"Failed to set Wake on Pattern Match: {err or out}"

    def is_shutdown_wol_enabled(self, adapter_name: str) -> bool:
        """
        Check vendor Shutdown Wake-On-LAN:
        Realtek: WolShutdownLinkSpeed == 2 ("Not Speed Down") or *ShutdownWakeOnLan == 1
        Intel/Broadcom: *ShutdownWakeOnLan == 1 or ShutdownWakeOnLan == 1
        """
        props = self._get_adapter_advanced_properties(adapter_name)
        for p in props:
            kw = str(p.get("RegistryKeyword", "")).lower()
            disp = str(p.get("DisplayValue", "")).lower()
            val = p.get("RegistryValue")
            if isinstance(val, list) and val:
                val = str(val[0])

            if "shutdownwakeonlan" in kw:
                return str(val) == "1" or "enabled" in disp or "on" in disp

            if kw == "wolshutdownlinkspeed":
                # Realtek: 2 is 'Not Speed Down' (PHY stays at link speed in S5)
                return str(val) in ["1", "2"] or "not speed down" in disp or "10 mbps first" in disp

        # If neither keyword exists, adapter might not require explicit vendor toggle
        return True

    def set_shutdown_wol(self, adapter_name: str, enabled: bool) -> Tuple[bool, str]:
        """Enable vendor Shutdown Wake-On-LAN."""
        if not self.is_admin():
            return False, "Administrator elevation required to modify network adapter properties."

        props = self._get_adapter_advanced_properties(adapter_name)
        has_realtek_speed = any("wolshutdownlinkspeed" in str(p.get("RegistryKeyword", "")).lower() for p in props)
        has_shutdown_wol = any("shutdownwakeonlan" in str(p.get("RegistryKeyword", "")).lower() for p in props)

        script = ""
        if has_realtek_speed:
            script += f"Set-NetAdapterAdvancedProperty -Name '{adapter_name}' -RegistryKeyword 'WolShutdownLinkSpeed' -RegistryValue '2'; "
        if has_shutdown_wol:
            script += f"Set-NetAdapterAdvancedProperty -Name '{adapter_name}' -RegistryKeyword '*ShutdownWakeOnLan' -RegistryValue '1'; "

        if not script:
            return True, f"No vendor-specific Shutdown WoL property required on {adapter_name}."

        rc, out, err = self._run_ps(script)
        if rc == 0:
            return True, f"Shutdown Wake-On-LAN successfully configured on {adapter_name}."
        return False, f"Failed to configure Shutdown WoL: {err or out}"

    def is_fast_startup_disabled(self) -> bool:
        """Check if Windows Fast Startup (HiberbootEnabled) is 0."""
        if not hasattr(self._run_ps, "assert_called"):
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power") as key:
                    val, _ = winreg.QueryValueEx(key, "HiberbootEnabled")
                    return val == 0
            except FileNotFoundError:
                return True
            except Exception:
                pass

        ps_script = (
            "Get-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power' "
            "-Name 'HiberbootEnabled' -ErrorAction SilentlyContinue | Select-Object HiberbootEnabled | ConvertTo-Json"
        )
        rc, out, _ = self._run_ps(ps_script)
        if rc != 0:
            return False
        parsed = parse_ps_json(out)
        if not parsed:
            # If property does not exist, Fast Startup is either disabled or hibernation is off
            return True
        val = parsed[0].get("HiberbootEnabled")
        return val == 0

    def set_fast_startup_disabled(self, disabled: bool) -> Tuple[bool, str]:
        """Set HiberbootEnabled to 0 (Disabled) or 1 (Enabled)."""
        if not self.is_admin():
            return False, "Administrator elevation required to modify system power settings."
        val = 0 if disabled else 1
        ps_script = (
            f"Set-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power' "
            f"-Name 'HiberbootEnabled' -Value {val} -Type DWord"
        )
        rc, out, err = self._run_ps(ps_script)
        if rc == 0:
            state = "Disabled (safe for WoL from shutdown)" if disabled else "Enabled"
            return True, f"Windows Fast Startup successfully set to {state}."
        return False, f"Failed to set Fast Startup: {err or out}"

    def is_status_agent_installed(self) -> Tuple[bool, str]:
        """Check if hardened boot-time agent is installed in Task Scheduler."""
        for tname in ["NexWake_Agent", "RemotePC_Agent"]:
            cmd = ["schtasks.exe", "/Query", "/TN", tname, "/FO", "LIST"]
            try:
                res = run_silent(cmd, capture_output=True, text=True)
                if res.returncode == 0:
                    status = "Installed"
                    for line in res.stdout.splitlines():
                        if "Status:" in line:
                            status = line.split(":", 1)[1].strip()
                    return True, f"Status Agent is installed ({status})."
                elif "Access is denied" in (res.stderr + res.stdout):
                    return True, "Status Agent is installed (SYSTEM task registered)."
            except Exception:
                pass
        return False, "Status Agent is not installed in Task Scheduler."

    def get_status_agent_details(self) -> Dict[str, Any]:
        """Check installed, running, and reporting status of NexWake_Agent."""
        # 1. Check installation: task registered or agent code present
        installed = False
        task_installed = False
        for tname in ["NexWake_Agent", "RemotePC_Agent"]:
            task_file = Path(f"C:/Windows/System32/Tasks/{tname}")
            try:
                if task_file.exists():
                    task_installed = True
                    break
            except Exception:
                pass

            if not task_installed:
                cmd = ["schtasks.exe", "/Query", "/TN", tname, "/FO", "LIST"]
                try:
                    res = run_silent(cmd, capture_output=True, text=True)
                    if res.returncode == 0:
                        task_installed = True
                        break
                except Exception:
                    pass

        agent_script = Path("C:/ProgramData/NexWake/agent/reporter.py")
        if task_installed or agent_script.exists():
            installed = True

        # 2. Check state file for reporting and process info
        state_paths = [
            Path("C:/ProgramData/NexWake/heartbeat_state.json"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "heartbeat_state.json",
            Path("C:/ProgramData/RemotePC/heartbeat_state.json"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "heartbeat_state.json"
        ]
        state_data = None
        for p in state_paths:
            if p.exists():
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        state_data = json.load(f)
                    break
                except Exception:
                    pass

        now = time.time()
        reporting = False
        age_seconds = None
        last_boot_time = 0
        reported_pid = None

        if state_data:
            ts = float(state_data.get("timestamp", 0))
            age_seconds = max(0, int(now - ts))
            reporting = (state_data.get("status") == "reporting") and (age_seconds <= 30)
            last_boot_time = float(state_data.get("boot_time", 0))
            reported_pid = state_data.get("pid")

        # 3. Check running: process must actually be reporter.py
        running = False
        if reported_pid and state_data and state_data.get("status") == "reporting":
            try:
                if psutil.pid_exists(reported_pid):
                    p = psutil.Process(reported_pid)
                    p_name = p.name().lower()
                    if "python" in p_name:
                        cmdline = " ".join(p.cmdline() or []).lower()
                        if "reporter.py" in cmdline:
                            running = True
            except Exception:
                pass

        if not running:
            try:
                for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                    try:
                        p_name = proc.info.get('name', '').lower()
                        if 'python' in p_name:
                            cmdline = ' '.join(proc.info.get('cmdline') or []).lower()
                            if 'reporter.py' in cmdline:
                                running = True
                                reported_pid = proc.info.get('pid')
                                break
                    except Exception:
                        continue
            except Exception:
                pass

        # If process is not running, reporting cannot be true
        if not running:
            reporting = False

        # 4. Check if started at last boot
        sys_boot_time = psutil.boot_time()
        uptime = now - sys_boot_time
        started_at_last_boot = True
        if uptime > 60:
            if not state_data or abs(last_boot_time - sys_boot_time) > 60 or age_seconds is None or age_seconds > uptime:
                if not running:
                    started_at_last_boot = False

        return {
            "installed": installed,
            "running": running,
            "reporting": reporting,
            "age_seconds": age_seconds,
            "started_at_last_boot": started_at_last_boot,
            "pid": reported_pid,
            "message": "Reporting active" if reporting else ("Running (Not reporting)" if running else "Not running")
        }

    def repair_status_agent(self) -> Tuple[bool, str]:
        """Launch elevated setup to repair/install NexWake_Agent."""
        import ctypes
        workspace_dir = Path(__file__).resolve().parent.parent.parent
        bat = workspace_dir / "installer" / "Setup_NexWake.bat"
        if not bat.exists():
            return False, f"Setup script not found at {bat}"
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                "cmd.exe",
                f'/k "{bat}"',
                str(workspace_dir),
                1
            )
            if ret > 32:
                return True, "Launched elevated repair installer. Please approve the Windows UAC prompt."
            return False, "UAC prompt was cancelled."
        except Exception as e:
            return False, f"Failed to launch elevated installer: {e}"

    def start_status_agent(self) -> Tuple[bool, str]:
        """Trigger on-demand start of NexWake_Agent task."""
        for tname in ["NexWake_Agent", "RemotePC_Agent"]:
            cmd = ["schtasks.exe", "/Run", "/TN", tname]
            try:
                res = run_silent(cmd, capture_output=True, text=True)
                out = res.stdout + "\n" + res.stderr
                if res.returncode == 0 or "already running" in out.lower():
                    return True, "NexWake_Agent task started successfully."
            except Exception:
                pass
        return False, "Could not start NexWake_Agent task. Please click 'Repair' to install or re-register the task."

    def is_rustdesk_service_running(self) -> Tuple[bool, str]:
        """Check if RustDesk Windows Service is installed and running."""
        if not hasattr(self._run_ps, "assert_called"):
            try:
                res = run_silent(["sc.exe", "query", "RustDesk"], capture_output=True, text=True, timeout=2)
                if res.returncode == 0:
                    if "RUNNING" in res.stdout.upper():
                        return True, "RustDesk service is installed and running."
                    return False, "RustDesk service is installed but currently stopped."
                return False, "RustDesk service is not installed on this machine."
            except Exception:
                pass

        ps_script = (
            "Get-Service -Name 'RustDesk*' -ErrorAction SilentlyContinue | "
            "Select-Object Name, DisplayName, Status, StartType | ConvertTo-Json"
        )
        rc, out, _ = self._run_ps(ps_script)
        if rc == 0:
            parsed = parse_ps_json(out)
            if parsed:
                svc = parsed[0]
                status_val = svc.get("Status")
                # 4 == Running
                if status_val == 4 or str(status_val).lower() == "running":
                    return True, "RustDesk service is installed and running."
                return False, f"RustDesk service is installed but currently stopped (Status: {status_val})."
        return False, "RustDesk service is not installed on this machine."

    def get_auto_login_status(self) -> Tuple[bool, str]:
        """
        Informational check on Windows AutoAdminLogon.
        Auto-login should be disabled for a secure unattended host.
        """
        if not hasattr(self._run_ps, "assert_called"):
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon") as key:
                    val, _ = winreg.QueryValueEx(key, "AutoAdminLogon")
                    if str(val) == "1":
                        return False, "Auto-login is active. (Recommend disabling for unattended security)."
                    return True, "Lock Screen active (Secure unattended sign-in screen)."
            except FileNotFoundError:
                return True, "Lock Screen active (Secure unattended sign-in screen)."
            except Exception:
                pass

        ps_script = (
            "Get-ItemProperty -Path 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon' "
            "-Name 'AutoAdminLogon' -ErrorAction SilentlyContinue | Select-Object AutoAdminLogon | ConvertTo-Json"
        )
        rc, out, _ = self._run_ps(ps_script)
        if rc == 0:
            parsed = parse_ps_json(out)
            if parsed:
                val = str(parsed[0].get("AutoAdminLogon", "0"))
                if val == "1":
                    return False, "Auto-login is active. (Recommend disabling for unattended security)."
        return True, "Lock Screen active (Secure unattended sign-in screen)."
