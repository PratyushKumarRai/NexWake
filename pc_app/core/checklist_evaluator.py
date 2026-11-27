"""
Remote PC: Readiness Checklist Evaluator (pc_app/core/checklist_evaluator.py)
Evaluates and remediates system, power, adapter, and service readiness for Wake-on-LAN.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict, Any

from pc_app.platforms.base import WakeConfigurator

@dataclass
class ChecklistItem:
    id: str
    title: str
    status: str          # "green", "red", "amber", "grey"
    status_label: str    # "Enabled", "Disabled", "Running", "Informational", "Attention"
    explanation: str     # Plain-language 1-line explanation
    can_fix: bool        # Whether a "Fix" button should be offered
    fix_action_name: str # Internal action key
    extra_action_name: Optional[str] = None # e.g. "start_status_agent"
    extra_action_label: Optional[str] = None # e.g. "Start now"

class ReadinessEvaluator:
    """Evaluates readiness items against the system."""

    def __init__(self, configurator: WakeConfigurator):
        self.configurator = configurator

    def evaluate_all(self) -> Tuple[List[ChecklistItem], Optional[Dict[str, Any]]]:
        """
        Evaluate all 8 checklist rows and return (items, primary_wired_adapter).
        """
        if hasattr(self.configurator, "clear_cache"):
            self.configurator.clear_cache()

        items: List[ChecklistItem] = []
        primary_adapter = self.configurator.get_primary_wired_adapter()
        adapter_name = primary_adapter.get("Name", "Ethernet") if primary_adapter else ""

        # 1. Wake on Magic Packet
        if primary_adapter:
            wol_magic = self.configurator.is_wake_on_magic_packet_enabled(adapter_name)
            items.append(ChecklistItem(
                id="wake_on_magic_packet",
                title="Wake on Magic Packet",
                status="green" if wol_magic else "red",
                status_label="Enabled" if wol_magic else "Disabled",
                explanation=f"Allows the network card on '{adapter_name}' to power on the PC when a wake signal arrives.",
                can_fix=not wol_magic,
                fix_action_name="fix_wake_on_magic_packet"
            ))
        else:
            items.append(ChecklistItem(
                id="wake_on_magic_packet",
                title="Wake on Magic Packet",
                status="red",
                status_label="No Adapter",
                explanation="No wired physical Ethernet adapter was detected on this PC.",
                can_fix=False,
                fix_action_name=""
            ))

        # 2. Pattern Match Spurious Wakeup Prevention
        if primary_adapter:
            pattern_disabled = self.configurator.is_wake_on_pattern_disabled(adapter_name)
            items.append(ChecklistItem(
                id="wake_on_pattern",
                title="Spurious Wakeup Prevention",
                status="green" if pattern_disabled else "amber",
                status_label="Disabled (Good)" if pattern_disabled else "Enabled (Spurious Wakes)",
                explanation="Prevents random background network traffic from unintentionally waking up your PC.",
                can_fix=not pattern_disabled,
                fix_action_name="fix_wake_on_pattern"
            ))
        else:
            items.append(ChecklistItem(
                id="wake_on_pattern",
                title="Spurious Wakeup Prevention",
                status="grey",
                status_label="N/A",
                explanation="No wired adapter found.",
                can_fix=False,
                fix_action_name=""
            ))

        # 3. Vendor Shutdown Wake-On-LAN
        if primary_adapter:
            shutdown_wol = self.configurator.is_shutdown_wol_enabled(adapter_name)
            items.append(ChecklistItem(
                id="shutdown_wol",
                title="Shutdown Wake-On-LAN (Hardware Link)",
                status="green" if shutdown_wol else "red",
                status_label="Enabled" if shutdown_wol else "Disabled",
                explanation="Keeps the Ethernet port powered and energized while the PC is completely shut down (S5).",
                can_fix=not shutdown_wol,
                fix_action_name="fix_shutdown_wol"
            ))
        else:
            items.append(ChecklistItem(
                id="shutdown_wol",
                title="Shutdown Wake-On-LAN",
                status="grey",
                status_label="N/A",
                explanation="No wired adapter found.",
                can_fix=False,
                fix_action_name=""
            ))

        # 4. Windows Fast Startup (Hiberboot)
        fast_startup_off = self.configurator.is_fast_startup_disabled()
        items.append(ChecklistItem(
            id="fast_startup",
            title="Windows Fast Startup (Hiberboot)",
            status="green" if fast_startup_off else "red",
            status_label="Disabled (Good)" if fast_startup_off else "Enabled (Blocks WoL)",
            explanation="Fast Startup leaves the PC in a hybrid hibernate state that disables the network card on shutdown.",
            can_fix=not fast_startup_off,
            fix_action_name="fix_fast_startup"
        ))

        # 5. PC Status Agent (Boot-Time SYSTEM Task)
        details = self.configurator.get_status_agent_details()
        installed = details.get("installed", False)
        running = details.get("running", False)
        reporting = details.get("reporting", False)
        age = details.get("age_seconds")
        started_boot = details.get("started_at_last_boot", True)

        inst_str = "yes" if installed else "no"
        run_str = "yes" if running else "no"
        if reporting:
            rep_str = f"yes ({age}s ago)"
            status_color = "green"
            explanation = f"Agent is actively reporting to the broker (last heartbeat {age}s ago)."
            can_fix = False
            fix_action = ""
            extra_action = "start_status_agent"
            extra_label = "Restart"
        elif running:
            rep_str = f"no ({age}s ago)" if age is not None else "no"
            status_color = "amber"
            explanation = f"Agent is running but cannot reach the broker (last reported {age}s ago). Check internet connection." if age is not None else "Agent is running but cannot reach the broker. Check internet connection."
            can_fix = True
            fix_action = "fix_status_agent"
            extra_action = "start_status_agent"
            extra_label = "Start now"
        elif installed:
            rep_str = "no"
            status_color = "red"
            if not started_boot:
                explanation = "The agent did not start at last boot. Click Repair to re-register the startup task."
            else:
                explanation = "The agent is installed but not running in Session 0. Click 'Start now'."
            can_fix = True
            fix_action = "fix_status_agent"
            extra_action = "start_status_agent"
            extra_label = "Start now"
        else:
            rep_str = "no"
            status_color = "red"
            explanation = "Reports PC online/offline status before anyone signs in and enables remote health telemetry."
            can_fix = True
            fix_action = "fix_status_agent"
            extra_action = None
            extra_label = None

        status_label = f"Installed: {inst_str} | Running: {run_str} | Reporting: {rep_str}"

        items.append(ChecklistItem(
            id="status_agent",
            title="Background Status Reporter (SYSTEM)",
            status=status_color,
            status_label=status_label,
            explanation=explanation,
            can_fix=can_fix,
            fix_action_name=fix_action,
            extra_action_name=extra_action,
            extra_action_label=extra_label
        ))

        # 6. RustDesk Windows Remote Service
        rd_running, rd_msg = self.configurator.is_rustdesk_service_running()
        items.append(ChecklistItem(
            id="rustdesk_service",
            title="RustDesk Remote Control Service",
            status="green" if rd_running else "red",
            status_label="Running" if rd_running else "Not Running",
            explanation="Unattended remote desktop service that starts automatically at boot to allow pre-login access.",
            can_fix=not rd_running,
            fix_action_name="fix_rustdesk_service"
        ))

        # 7. Auto-Login State (Informational)
        autologin_ok, autologin_msg = self.configurator.get_auto_login_status()
        items.append(ChecklistItem(
            id="auto_login",
            title="Windows Account Sign-In State",
            status="grey" if autologin_ok else "amber",
            status_label="Lock Screen Active" if autologin_ok else "Auto-Login Active",
            explanation=autologin_msg,
            can_fix=False,
            fix_action_name=""
        ))

        # 8. Motherboard BIOS / UEFI Wake-on-LAN Note (The BIOS Boundary Rule)
        items.append(ChecklistItem(
            id="bios_note",
            title="Motherboard BIOS / UEFI Wake Setting",
            status="grey",
            status_label="Check in BIOS",
            explanation="Windows cannot view motherboard BIOS settings. Verify 'Resume by PCIe Device' is Enabled in BIOS.",
            can_fix=False,
            fix_action_name=""
        ))

        return items, primary_adapter

    def fix_item(self, action_name: str) -> Tuple[bool, str]:
        """Apply targeted remediation for a single checklist item."""
        primary_adapter = self.configurator.get_primary_wired_adapter()
        adapter_name = primary_adapter.get("Name", "Ethernet") if primary_adapter else ""

        if action_name == "fix_wake_on_magic_packet":
            if not adapter_name:
                return False, "No wired adapter found."
            return self.configurator.set_wake_on_magic_packet(adapter_name, True)

        elif action_name == "fix_wake_on_pattern":
            if not adapter_name:
                return False, "No wired adapter found."
            return self.configurator.set_wake_on_pattern(adapter_name, True)

        elif action_name == "fix_shutdown_wol":
            if not adapter_name:
                return False, "No wired adapter found."
            return self.configurator.set_shutdown_wol(adapter_name, True)

        elif action_name == "fix_fast_startup":
            return self.configurator.set_fast_startup_disabled(True)

        elif action_name == "start_status_agent":
            return self.configurator.start_status_agent()

        elif action_name == "fix_status_agent":
            if hasattr(self.configurator, "repair_status_agent"):
                return self.configurator.repair_status_agent()
            return True, "navigate_to_agent_page"

        return False, f"Unknown fix action: {action_name}"

    def fix_all(self) -> List[Tuple[str, bool, str]]:
        """Fix all remediable items in sequence."""
        results = []
        items, _ = self.evaluate_all()
        for it in items:
            if it.can_fix and it.fix_action_name:
                ok, msg = self.fix_item(it.fix_action_name)
                results.append((it.title, ok, msg))
        return results
