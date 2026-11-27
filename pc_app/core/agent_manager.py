"""
Remote PC: Agent Manager & Security Audit Helper (pc_app/core/agent_manager.py)
Wraps manage_service.py to provide install, repair, uninstall, and plain-language security audit results.
"""

import sys
import subprocess
from pathlib import Path
from typing import Tuple, Dict, Any, List

from remotepc.core.process_utils import run_silent, NO_WINDOW_FLAG

WORKSPACE_DIR = Path(__file__).resolve().parent.parent.parent

class AgentManager:
    """Manages installation, repair, uninstallation, and security audits of the background agent."""

    def __init__(self):
        self.script_path = WORKSPACE_DIR / "pc_agent" / "manage_service.py"
        self.python_exe = sys.executable

    def query_status(self) -> Dict[str, Any]:
        """Query agent status from manage_service.py."""
        cmd = [self.python_exe, str(self.script_path), "status"]
        try:
            res = run_silent(cmd, capture_output=True, text=True, timeout=10)
            out = res.stdout
            is_installed = "is NOT installed" not in out
            return {
                "success": res.returncode == 0,
                "is_installed": is_installed,
                "output": out
            }
        except Exception as e:
            return {
                "success": False,
                "is_installed": False,
                "output": f"Error querying status: {e}"
            }

    def install_or_repair(self) -> Tuple[bool, str, List[Dict[str, str]]]:
        """
        Execute manage_service.py install.
        Returns (success, raw_output, audit_rows).
        """
        cmd = [self.python_exe, str(self.script_path), "install"]
        try:
            res = run_silent(cmd, capture_output=True, text=True, timeout=30)
            out = res.stdout + "\n" + res.stderr
            ok = (res.returncode == 0) and ("registered successfully" in out or "applied successfully" in out)
            
            # Parse security audit table
            audit_rows: List[Dict[str, str]] = []
            parsing_audit = False
            for line in out.splitlines():
                if "Security Audit: Normal User Write Permissions" in line:
                    parsing_audit = True
                    continue
                if parsing_audit and ("PASS" in line or "FAIL" in line):
                    # Format: "  [ PASS ] Interpreter Binary : No write permissions found"
                    parts = line.strip().split(":", 1)
                    if len(parts) == 2:
                        status_part = parts[0].strip()
                        detail_part = parts[1].strip()
                        status = "PASS" if "PASS" in status_part else "FAIL"
                        label = status_part.replace("[ PASS ]", "").replace("[ FAIL ]", "").strip()
                        audit_rows.append({
                            "status": status,
                            "component": label,
                            "detail": detail_part
                        })
            
            return ok, out, audit_rows
        except Exception as e:
            return False, f"Execution failed: {e}", []

    def uninstall(self) -> Tuple[bool, str]:
        """Execute manage_service.py uninstall."""
        cmd = [self.python_exe, str(self.script_path), "uninstall"]
        try:
            res = run_silent(cmd, capture_output=True, text=True, timeout=20)
            out = res.stdout + "\n" + res.stderr
            ok = (res.returncode == 0) or ("uninstalled" in out.lower())
            return ok, out
        except Exception as e:
            return False, f"Execution failed: {e}"
