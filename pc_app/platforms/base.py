"""
Remote PC: Abstract Wake Configurator Interface (pc_app/platform/base.py)
Defines cross-platform interface for power, network adapter, and service management.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Tuple, Optional

class WakeConfigurator(ABC):
    """Abstract interface for hardware, adapter, and power configuration."""

    @abstractmethod
    def get_wired_adapters(self) -> List[Dict[str, Any]]:
        """List all wired physical network adapters."""
        pass

    @abstractmethod
    def get_primary_wired_adapter(self) -> Optional[Dict[str, Any]]:
        """Return the primary connected wired adapter, or first wired adapter."""
        pass

    @abstractmethod
    def is_wake_on_magic_packet_enabled(self, adapter_name: str) -> bool:
        """Check if Wake on Magic Packet (*WakeOnMagicPacket) is enabled (1)."""
        pass

    @abstractmethod
    def set_wake_on_magic_packet(self, adapter_name: str, enabled: bool) -> Tuple[bool, str]:
        """Enable or disable Wake on Magic Packet on the specified adapter."""
        pass

    @abstractmethod
    def is_wake_on_pattern_disabled(self, adapter_name: str) -> bool:
        """Check if Wake on Pattern Match (*WakeOnPattern) is disabled (0)."""
        pass

    @abstractmethod
    def set_wake_on_pattern(self, adapter_name: str, disabled: bool) -> Tuple[bool, str]:
        """Disable Wake on Pattern Match to prevent spurious wakeups."""
        pass

    @abstractmethod
    def is_shutdown_wol_enabled(self, adapter_name: str) -> bool:
        """Check if Shutdown Wake-On-LAN / WolShutdownLinkSpeed is enabled."""
        pass

    @abstractmethod
    def set_shutdown_wol(self, adapter_name: str, enabled: bool) -> Tuple[bool, str]:
        """Enable vendor Shutdown Wake-On-LAN to keep PHY energized in S5."""
        pass

    @abstractmethod
    def is_fast_startup_disabled(self) -> bool:
        """Check if Windows Fast Startup (HiberbootEnabled) is disabled (0)."""
        pass

    @abstractmethod
    def set_fast_startup_disabled(self, disabled: bool) -> Tuple[bool, str]:
        """Disable Windows Fast Startup to ensure clean ACPI S5 shutdown."""
        pass

    @abstractmethod
    def is_status_agent_installed(self) -> Tuple[bool, str]:
        """Check if hardened boot-time agent is installed in Task Scheduler."""
        pass

    @abstractmethod
    def get_status_agent_details(self) -> Dict[str, Any]:
        """Return detailed status dictionary: installed, running, reporting, age_seconds, etc."""
        pass

    @abstractmethod
    def start_status_agent(self) -> Tuple[bool, str]:
        """Trigger on-demand start of NexWake_Agent task."""
        pass

    @abstractmethod
    def is_rustdesk_service_running(self) -> Tuple[bool, str]:
        """Check if RustDesk Windows Service is installed and running."""
        pass

    @abstractmethod
    def get_auto_login_status(self) -> Tuple[bool, str]:
        """Informational check on Windows AutoAdminLogon."""
        pass

    @abstractmethod
    def is_admin(self) -> bool:
        """Check if the current process has administrative elevation."""
        pass

    @abstractmethod
    def relaunch_elevated(self) -> bool:
        """Relaunch the current application with administrative elevation."""
        pass
