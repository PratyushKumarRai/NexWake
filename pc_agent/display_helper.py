#!/usr/bin/env python3
"""
Remote PC: Interactive Session Display Helper (pc_agent/display_helper.py)
Runs inside the logged-in user desktop session (Session 1).
Provides lease-based resolution matching, automated 10-second rollback on disconnect,
and enforces native 2560x1440 @ 180 Hz at logon and session end.
"""

import os
import sys
import time
import json
import logging
from pathlib import Path
from typing import Optional, Dict, Any, Tuple

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("display_helper")

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

try:
    from remotepc.core.display_manager import (
        query_active_display_mode,
        restore_native_display,
        apply_display_mode,
        load_native_profile,
        get_display_state_path,
        get_display_command_path,
        save_native_profile,
        is_desktop_locked_or_signin
    )
except ImportError:
    # Standalone fallback if package structure differs
    from display_manager import (
        query_active_display_mode,
        restore_native_display,
        apply_display_mode,
        load_native_profile,
        get_display_state_path,
        get_display_command_path,
        save_native_profile,
        is_desktop_locked_or_signin
    )

def is_rustdesk_remote_session_active() -> bool:
    """
    Detect whether an incoming RustDesk remote session is currently connected.
    Checks '%APPDATA%/RustDesk/log/cm/RustDesk_rCURRENT.log' (event log):
    Scans backwards for 'Got new connection' / 'ipc task begin' vs 'ipc task end' / 'cm ipc connection closed'.
    """
    if sys.platform != "win32":
        return False

    # Check Connection Manager Log
    appdata = os.environ.get("APPDATA")
    candidates = []
    if appdata:
        candidates.append(Path(appdata) / "RustDesk" / "log" / "cm")
    else:
        user_home = Path.home()
        candidates.append(user_home / "AppData" / "Roaming" / "RustDesk" / "log" / "cm")

    for cm_dir in candidates:
        cur_log = cm_dir / "RustDesk_rCURRENT.log"
        if cur_log.exists():
            try:
                # If file hasn't been touched in over 2 hours, likely stale
                if (time.time() - cur_log.stat().st_mtime) > 7200:
                    continue
                with open(cur_log, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
                for line in reversed(lines[-60:]):
                    if "ipc task end" in line or "cm ipc connection closed" in line or "connection closed" in line:
                        return False
                    if "Got new connection" in line or "ipc task begin" in line or "conn_id:" in line:
                        return True
            except Exception:
                pass
    return False

LEASE_TIMEOUT_SECONDS = 10.0

class DisplaySessionHelper:
    def __init__(self):
        self.running = True
        self.state_file = get_display_state_path()
        self.command_file = get_display_command_path()
        self.match_active = False
        self.lease_expiry = 0.0
        self.target_resolution: Optional[Tuple[int, int]] = None
        self.last_command_id = ""
        self.native_profile = load_native_profile() or {}
        
        # Ensure native profile has baseline
        if not self.native_profile:
            save_native_profile(width=2560, height=1440, refresh_rate_hz=180)
            self.native_profile = load_native_profile() or {}

    def update_state_file(self, status: str = "idle", error: Optional[str] = None):
        """Publish non-secret live display state for PC App and System Agent."""
        now = time.time()
        lease_remaining = max(0.0, round(self.lease_expiry - now, 1)) if self.match_active else 0.0
        cur_mode = query_active_display_mode() or {}
        is_locked = is_desktop_locked_or_signin()
        effective_status = "sign_in_screen" if is_locked else status
        
        data = {
            "helper_running": True,
            "pid": os.getpid(),
            "timestamp": int(now),
            "status": effective_status,
            "is_locked": is_locked,
            "match_active": self.match_active,
            "lease_remaining_seconds": lease_remaining,
            "target_resolution": list(self.target_resolution) if self.target_resolution else None,
            "current_mode": cur_mode,
            "native_mode": {
                "width": self.native_profile.get("native_width", 2560),
                "height": self.native_profile.get("native_height", 1440),
                "refresh_rate_hz": self.native_profile.get("refresh_rate_hz", 180)
            },
            "error": error
        }

        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_target = self.state_file.with_suffix(".tmp")
            with open(tmp_target, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            tmp_target.replace(self.state_file)
        except Exception as e:
            logger.debug("Failed updating display state file: %s", e)

    def process_incoming_command(self):
        """
        Check for pending commands from local agent / laptop relay.
        Only accepts:
        1. set_resolution (width, height, lease_seconds)
        2. restore_native
        3. ping_lease
        """
        if not self.command_file.exists():
            return

        try:
            with open(self.command_file, "r", encoding="utf-8") as f:
                cmd = json.load(f)
        except Exception:
            return

        cmd_id = cmd.get("id") or str(cmd.get("timestamp", ""))
        if cmd_id and cmd_id == self.last_command_id:
            return

        self.last_command_id = cmd_id
        action = cmd.get("action", "").lower().strip()

        logger.info("Received display command: action='%s'", action)

        if action in ("set_resolution", "display_lease"):
            if is_desktop_locked_or_signin():
                msg = "Display mode changes are blocked while the Windows sign-in or lock screen is active. Falling back to Scale to fit."
                logger.warning(msg)
                self.update_state_file(status="sign_in_screen", error=msg)
                return

            w = int(cmd.get("width", 0))
            h = int(cmd.get("height", 0))
            if w > 0 and h > 0:
                if not self.match_active or (w, h) != self.target_resolution:
                    logger.info("Setting dynamic display resolution to match laptop: %dx%d (in-memory only)", w, h)
                    ok, msg, new_mode = apply_display_mode(w, h, refresh_rate_hz=180, persistent=False)
                    if ok:
                        self.match_active = True
                        self.target_resolution = (w, h)
                        self.lease_expiry = time.time() + LEASE_TIMEOUT_SECONDS
                        self.update_state_file(status="matching", error=None)
                        logger.info("Dynamic mode applied successfully: %s", msg)
                    else:
                        logger.warning("Dynamic mode failed: %s", msg)
                        self.update_state_file(status="failed", error=msg)
                else:
                    # Refresh existing lease
                    self.lease_expiry = time.time() + LEASE_TIMEOUT_SECONDS
                    logger.debug("Lease ping refreshed. Expiry in %.1fs", LEASE_TIMEOUT_SECONDS)

        elif action == "ping_lease":
            if self.match_active:
                self.lease_expiry = time.time() + LEASE_TIMEOUT_SECONDS
                logger.debug("Lease ping refreshed. Expiry in %.1fs", LEASE_TIMEOUT_SECONDS)

        elif action == "restore_native":
            logger.info("Manual restore to native requested.")
            self.execute_native_restore(reason="explicit_request")

        # Clear processed command file
        try:
            self.command_file.unlink(missing_ok=True)
        except Exception:
            pass

    def execute_native_restore(self, reason: str = "session_end"):
        """Restore native 2560x1440 @ 180 Hz mode and verify."""
        logger.info("Executing native display restore (reason: %s)...", reason)
        # Strictly dynamic in-memory mode (CDS_DYNAMIC = 0). Never write to Windows registry.
        ok, msg, mode = restore_native_display(persistent=False)
        self.match_active = False
        self.target_resolution = None
        self.lease_expiry = 0.0

        if ok:
            logger.info("Native display restored successfully: %s", msg)
            self.update_state_file(status="idle", error=None)
        else:
            logger.error("Failed to restore native display: %s", msg)
            self.update_state_file(status="restore_error", error=msg)

    def run(self):
        """Main event loop."""
        logger.info("Remote PC Display Helper starting in interactive user session (PID %d)...", os.getpid())

        native_w = self.native_profile.get("native_width", 2560)
        native_h = self.native_profile.get("native_height", 1440)
        native_f = self.native_profile.get("refresh_rate_hz", 180)

        # 1. Startup/Logon verification check: wait for desktop initialization and enforce native mode
        startup_retries = 0
        while startup_retries < 15:
            cur = query_active_display_mode() or {}
            if (cur.get("width") == native_w and cur.get("height") == native_h and cur.get("refresh_rate_hz", 0) >= native_f):
                logger.info("Display is verified at native mode (%dx%d @ %dHz).", native_w, native_h, native_f)
                break
            logger.warning("Display at startup (%dx%d @ %dHz) does not match native (%dx%d @ %dHz). Restoring now (attempt %d/15)...",
                           cur.get("width", 0), cur.get("height", 0), cur.get("refresh_rate_hz", 0),
                           native_w, native_h, native_f, startup_retries + 1)
            self.execute_native_restore(reason="logon_mismatch")
            cur_after = query_active_display_mode() or {}
            if (cur_after.get("width") == native_w and cur_after.get("height") == native_h and cur_after.get("refresh_rate_hz", 0) >= native_f):
                logger.info("Native display verified successfully after restore.")
                break
            startup_retries += 1
            time.sleep(1.0)

        self.update_state_file(status="idle")

        watchdog_check_counter = 0
        session_was_active = False

        while self.running:
            try:
                # 2. Check for explicit incoming commands (from local agent/scripts)
                self.process_incoming_command()

                # 3. Check live RustDesk remote session status
                session_is_active = is_rustdesk_remote_session_active()

                if session_is_active:
                    self.match_active = True
                    self.lease_expiry = time.time() + LEASE_TIMEOUT_SECONDS
                    session_was_active = True
                else:
                    if session_was_active:
                        # Remote session has just disconnected!
                        logger.info("Remote session ended. Auto-restoring native display (2560x1440 @ 180Hz)...")
                        session_was_active = False
                        self.match_active = False
                        time.sleep(1.0)  # Grace period for RustDesk cleanup
                        self.execute_native_restore(reason="session_disconnect")

                    if self.match_active:
                        # Fallback for explicitly commanded match lease
                        now = time.time()
                        if now > self.lease_expiry:
                            logger.warning("Lease expired (no ping received for %.1fs). Automatically rolling back to native mode!",
                                           LEASE_TIMEOUT_SECONDS)
                            self.execute_native_restore(reason="lease_timeout")
                    else:
                        # 3b. Continuous Native Enforcement Watchdog (Safety Net for reboot / crash recovery)
                        # When NO remote session is active, ensure the PC stays at 2560x1440 @ 180 Hz!
                        watchdog_check_counter += 1
                        if watchdog_check_counter >= 3:
                            watchdog_check_counter = 0
                            cur = query_active_display_mode() or {}
                            if (cur.get("width") != native_w or cur.get("height") != native_h or cur.get("refresh_rate_hz", 0) < native_f):
                                if not is_desktop_locked_or_signin():
                                    logger.warning("Display watchdog detected mode mismatch (%dx%d @ %dHz vs native %dx%d @ %dHz) with no active session. Auto-healing now...",
                                                   cur.get("width", 0), cur.get("height", 0), cur.get("refresh_rate_hz", 0),
                                                   native_w, native_h, native_f)
                                    self.execute_native_restore(reason="reboot_recovery")

                # 4. Heartbeat update
                self.update_state_file(status="matching" if self.match_active else "idle")
                time.sleep(1.0)

            except KeyboardInterrupt:
                logger.info("Display helper exiting on user interrupt.")
                if self.match_active:
                    self.execute_native_restore(reason="process_exit")
                break
            except Exception as e:
                logger.error("Error in display helper loop: %s", e)
                time.sleep(1.0)

def main():
    helper = DisplaySessionHelper()
    helper.run()

if __name__ == "__main__":
    main()
