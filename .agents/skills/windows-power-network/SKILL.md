---
name: windows-power-network
description: >-
  Patterns for network adapter power management, WoL configuration, registry tweaks (Fast Startup),
  UAC elevation, driver workarounds, and cross-platform WakeConfigurator interface.
---

# Power & Network Readiness Guidelines

This skill provides patterns for configuring network adapters and system power settings to ensure reliable Wake-on-LAN from full shutdown.

## 1. Cross-Platform Interface: `WakeConfigurator`

To ensure future cross-platform extensibility, OS-specific operations sit behind an abstract interface:

```python
from abc import ABC, abstractmethod
from typing import List, Dict, Any

class WakeConfigurator(ABC):
    @abstractmethod
    def get_wired_adapters(self) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def is_wake_on_magic_packet_enabled(self, adapter_name: str) -> bool: ...
    @abstractmethod
    def set_wake_on_magic_packet(self, adapter_name: str, enabled: bool) -> bool: ...
    @abstractmethod
    def is_fast_startup_enabled(self) -> bool: ...
    @abstractmethod
    def set_fast_startup(self, enabled: bool) -> bool: ...
    @abstractmethod
    def is_admin(self) -> bool: ...
```

---

## 2. Windows Implementation Details

### Wired Adapter Advanced Properties
Executed via `powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass`:
- **Wake on Magic Packet (`*WakeOnMagicPacket`)**: Must be enabled (`1`).
- **Wake on Pattern Match (`*WakeOnPattern`)**: Must be disabled (`0`) to prevent spurious wakeups.
- **Shutdown Wake-On-LAN (`*ShutdownWakeOnLan` / `ShutdownWakeOnLan`)**:
  - Crucial for Realtek PCIe FE/GBE controllers on budget chipsets (such as Mercury H81).
  - Must be enabled (`1`) to leave the PHY energized in ACPI S5.

### Fast Startup (Hiberboot)
- **Registry Key**: `HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power`
- **Value**: `HiberbootEnabled` (`DWORD`)
- **Setting**: Set to `0` (Disabled). Fast Startup creates a hybrid hibernate image that frequently de-arms NICs on shutdown.

### RustDesk Readiness
- Verify that `rustdesk.exe` is installed, the background service is running, and a permanent password has been set.

---

## 3. The BIOS Boundary Rule

> [!CAUTION]
> **Hard Rule**: Windows userland cannot read or modify motherboard BIOS / UEFI settings. The PC Agent must **NEVER** claim to have checked or verified BIOS settings.

- Instead, provide a dedicated **BIOS Guide Screen**:
  - Direct instructions for entering setup (`Del` / `F2`).
  - Checklist: Enable `Resume by PCIe Device` / `Wake On LAN`, Disable `ErP` / `EuP`.
  - Explain that the **Test Wake** flow is the definitive verification that BIOS is configured properly.
