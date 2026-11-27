"""
Remote PC: Idle Auto-Shutdown Guard (pc_agent/idle_guard.py)
Implements a two-tier idle management system:
TIER 1 (Warning):
  - Configurable as "idle_warn_minutes" (default: 30 minutes; 0 = disabled).
  - Publishes a retained heartbeat with state "idle_warning".
  - Laptop dashboard can send "keep_alive" to snooze the warning by 30 minutes.
TIER 2 (Hard Shutdown):
  - Configurable as "idle_shutdown_hours" (default: 6 hours; 0 = disabled).
  - If total idle duration reaches this limit, publishes state "shutting_down" and
    triggers: shutdown /s /t 60 /c "RemotePC: idle for X hours"
"""

import os
import sys
import time
import json
import logging
import subprocess
from pathlib import Path
from typing import Optional, Callable, List, Tuple

try:
    from remotepc.core.process_utils import run_silent
except ImportError:
    from process_utils import run_silent

logger = logging.getLogger("pc_agent.idle_guard")

CONFIG_PATHS = [
    Path("C:/ProgramData/NexWake/config.json"),
    Path("C:/ProgramData/NexWake/local_pc_config.json"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "config.json",
    Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "local_pc_config.json",
    Path("C:/ProgramData/RemotePC/config.json"),
    Path("C:/ProgramData/RemotePC/local_pc_config.json"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "config.json",
    Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "local_pc_config.json",
]

def get_idle_warn_minutes(default: int = 30) -> int:
    """Read idle_warn_minutes from config (0 = disabled, default 30)."""
    for p in CONFIG_PATHS:
        if p and p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "idle_warn_minutes" in data:
                        return max(0, int(data["idle_warn_minutes"]))
            except Exception:
                pass
    return default

def get_idle_shutdown_hours(default: int = 6) -> int:
    """Read idle_shutdown_hours from config (0 = disabled, default 6)."""
    for p in CONFIG_PATHS:
        if p and p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if "idle_shutdown_hours" in data:
                        return max(0, int(data["idle_shutdown_hours"]))
            except Exception:
                pass
    return default

def get_idle_shutdown_minutes(default: int = 30) -> int:
    """Backward compatibility alias for Tier 1 warning minutes."""
    return get_idle_warn_minutes(default)

def set_idle_settings(warn_minutes: int, shutdown_hours: int) -> bool:
    """
    Save idle_warn_minutes and idle_shutdown_hours to C:/ProgramData/RemotePC/config.json
    and synchronize with local_pc_config.json if present.
    """
    warn_minutes = max(0, int(warn_minutes))
    shutdown_hours = max(0, int(shutdown_hours))
    success = False

    # 1. Primary configuration: C:/ProgramData/NexWake/config.json (and RemotePC)
    for primary in [Path("C:/ProgramData/NexWake/config.json"), Path("C:/ProgramData/RemotePC/config.json")]:
        try:
            data = {}
            if primary.exists():
                try:
                    with open(primary, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    data = {}
            data["idle_warn_minutes"] = warn_minutes
            data["idle_shutdown_hours"] = shutdown_hours
            primary.parent.mkdir(parents=True, exist_ok=True)
            with open(primary, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            success = True
        except Exception as e:
            logger.warning("Failed to write to %s: %s", primary, e)

    # 2. Also keep local_pc_config.json in sync
    for cfg_path in [
        Path("C:/ProgramData/NexWake/local_pc_config.json"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "local_pc_config.json",
        Path("C:/ProgramData/RemotePC/local_pc_config.json"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "local_pc_config.json"
    ]:
        if cfg_path and cfg_path.exists():
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                cdata["idle_warn_minutes"] = warn_minutes
                cdata["idle_shutdown_hours"] = shutdown_hours
                with open(cfg_path, "w", encoding="utf-8") as f:
                    json.dump(cdata, f, indent=2)
            except Exception:
                pass

    return success

def set_idle_shutdown_minutes(minutes: int) -> bool:
    """Backward compatibility wrapper."""
    cur_hours = get_idle_shutdown_hours(6)
    return set_idle_settings(warn_minutes=minutes, shutdown_hours=cur_hours)

def check_local_user_active() -> bool:
    """
    Check if an active local user session exists on the physical console.
    Uses 'query session' to determine if a console session is in Active state
    with a logged-in user.
    """
    if sys.platform != "win32":
        return False

    try:
        res = run_silent(["query", "session"], capture_output=True, text=True, timeout=5)
        if res.returncode == 0 or res.stdout:
            for line in res.stdout.splitlines()[1:]:
                parts = line.split()
                if not parts:
                    continue
                session_name = parts[0].lstrip(">").lower()
                if "console" in session_name:
                    lower_parts = [p.lower() for p in parts]
                    if "active" in lower_parts:
                        if len(parts) >= 4:
                            return True
    except Exception as e:
        logger.debug("query session check failed: %s", e)

    # Fallback to psutil.users()
    try:
        import psutil
        users = psutil.users()
        for u in users:
            term = (u.terminal or "").lower()
            if u.name and (term == "" or "console" in term):
                return True
    except Exception:
        pass

    return False

def check_remote_session_active(display_state_path: Optional[Path] = None) -> bool:
    """
    Detect whether a remote RustDesk session is currently active.
    Checks:
    1. display_state.json: match_active, status == 'matching', or lease_remaining_seconds > 0
    2. Named pipe \\\\.\\pipe\\RustDesk\\query_cm or connection manager log
    """
    # 1. Check display_state.json
    p = display_state_path or Path("C:/ProgramData/RemotePC/display_state.json")
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                ds = json.load(f)
                ts = ds.get("timestamp", 0)
                if (time.time() - ts) <= 20:  # Fresh state from display helper
                    if ds.get("match_active") is True:
                        return True
                    if ds.get("status") == "matching":
                        return True
                    if ds.get("lease_remaining_seconds", 0) > 0:
                        return True
        except Exception:
            pass

    # 2. Check RustDesk named pipe and connection manager log
    if sys.platform == "win32":
        try:
            if os.path.exists(r"\\.\pipe\RustDesk\query_cm"):
                return True
        except Exception:
            pass

        # Try display_helper's detector if available
        try:
            try:
                from pc_agent.display_helper import is_rustdesk_remote_session_active
            except ImportError:
                from display_helper import is_rustdesk_remote_session_active
            if is_rustdesk_remote_session_active():
                return True
        except Exception:
            pass

    return False

class IdleGuard:
    """
    Two-tier idle monitoring guard:
    - Tier 1: Warns at idle_warn_minutes (default 30m). Snoozable via keep_alive().
    - Tier 2: Hard shutdown at idle_shutdown_hours (default 6h) total idle time.
    """
    def __init__(
        self,
        warn_config_reader: Callable[[], int] = get_idle_warn_minutes,
        shutdown_config_reader: Callable[[], int] = get_idle_shutdown_hours,
        remote_checker: Callable[[], bool] = check_remote_session_active,
        local_checker: Callable[[], bool] = check_local_user_active,
        shutdown_executor: Optional[Callable[[List[str]], None]] = None,
        on_shutdown_callback: Optional[Callable[[str], None]] = None,
        on_warning_callback: Optional[Callable[[str], None]] = None,
        on_warning: Optional[Callable[[str], None]] = None,
        on_shutdown: Optional[Callable[[str], None]] = None,
        **kwargs
    ):
        self.warn_config_reader = warn_config_reader
        self.shutdown_config_reader = shutdown_config_reader
        self.remote_checker = remote_checker
        self.local_checker = local_checker
        self.shutdown_executor = shutdown_executor or self._default_shutdown_executor
        self.on_shutdown_callback = on_shutdown or on_shutdown_callback
        self.on_warning_callback = on_warning or on_warning_callback

        now = time.time()
        self.idle_start_time = now
        self.warn_snooze_until = 0.0
        self.was_remote_active = False
        self.is_warning_active = False
        self.shutdown_triggered = False

    def _default_shutdown_executor(self, cmd: List[str]):
        logger.warning("Executing shutdown command: %s", " ".join(cmd))
        run_silent(cmd, check=False)

    def keep_alive(self, now: Optional[float] = None):
        """
        'Keep On' clicked on laptop dashboard:
        Resets the Tier 1 warning and adds 30 mins before the warning fires again.
        Does NOT extend the hard shutdown limit (self.idle_start_time is unchanged).
        """
        if now is None:
            now = time.time()

        self.is_warning_active = False
        self.warn_snooze_until = now + 1800.0  # +30 minutes snooze
        logger.info(
            "Keep-alive received: Tier 1 warning reset and snoozed for 30 minutes (until %s). Hard limit remains unchanged.",
            time.ctime(self.warn_snooze_until)
        )

    def tick(self, now: Optional[float] = None) -> bool:
        """
        Evaluate two-tier idle conditions on periodic cycle.
        Returns True if Tier 2 shutdown was triggered, False otherwise.
        """
        if self.shutdown_triggered:
            return True

        if now is None:
            now = time.time()

        warn_minutes = self.warn_config_reader()
        shutdown_hours = self.shutdown_config_reader()

        # 1. Check if remote session is currently active
        remote_active = self.remote_checker()
        if remote_active:
            self.was_remote_active = True
            # Remote activity resets BOTH timers to zero
            self.idle_start_time = now
            self.warn_snooze_until = 0.0
            self.is_warning_active = False
            return False

        # 2. Reset timers when remote session ends
        if self.was_remote_active:
            self.was_remote_active = False
            self.idle_start_time = now
            self.warn_snooze_until = 0.0
            self.is_warning_active = False
            logger.info("Remote session ended. Idle timers reset to zero.")
            return False

        # 3. Check if local user is active at console
        local_active = self.local_checker()
        if local_active:
            # Local activity resets BOTH timers to zero
            self.idle_start_time = now
            self.warn_snooze_until = 0.0
            self.is_warning_active = False
            return False

        # 4. Neither remote session nor local user is active -> calculate total idle time
        total_idle_seconds = now - self.idle_start_time

        # --- TIER 2: HARD SHUTDOWN CHECK ---
        if shutdown_hours > 0:
            shutdown_threshold_seconds = shutdown_hours * 3600
            if total_idle_seconds >= shutdown_threshold_seconds:
                self.shutdown_triggered = True
                self.is_warning_active = False
                reason = f"No activity for {shutdown_hours} hours."
                cmd_reason = f"RemotePC: idle for {shutdown_hours} hours"
                logger.warning(
                    "Tier 2 Hard Shutdown: total idle duration reached %d seconds (%d hours). Executing shutdown...",
                    int(total_idle_seconds), shutdown_hours
                )

                if self.on_shutdown_callback:
                    try:
                        self.on_shutdown_callback(reason)
                    except Exception as e:
                        logger.error("Failed to run shutdown callback: %s", e)

                cmd = ["shutdown", "/s", "/t", "60", "/c", cmd_reason]
                try:
                    self.shutdown_executor(cmd)
                except Exception as e:
                    logger.error("Failed to execute shutdown: %s", e)
                return True

        # --- TIER 1: WARNING CHECK ---
        if warn_minutes > 0 and not self.is_warning_active:
            warn_threshold_seconds = warn_minutes * 60
            if total_idle_seconds >= warn_threshold_seconds and now >= self.warn_snooze_until:
                self.is_warning_active = True

                # Formulate plain warning reason
                if shutdown_hours > 0:
                    remaining_seconds = max(0, (shutdown_hours * 3600) - total_idle_seconds)
                    rem_h = round(remaining_seconds / 3600.0, 1)
                    if rem_h == int(rem_h):
                        rem_str = f"{int(rem_h)} hours" if int(rem_h) != 1 else "1 hour"
                    else:
                        rem_str = f"{rem_h} hours"
                    warn_reason = f"No activity for {warn_minutes} minutes. PC will shut down in {rem_str} if still idle."
                else:
                    warn_reason = f"No activity for {warn_minutes} minutes."

                logger.info("Tier 1 Warning triggered: %s", warn_reason)
                if self.on_warning_callback:
                    try:
                        self.on_warning_callback(warn_reason)
                    except Exception as e:
                        logger.error("Failed to run warning callback: %s", e)

        return False
