---
name: testing-and-hardware-checklist
description: >-
  Testing standards, pytest mocking patterns for Windows registry and subprocesses,
  and documentation structure for real physical hardware validation in HARDWARE_TESTS.md.
---

# Testing & Hardware Checklist Guidelines

This skill defines the testing hierarchy: automated unit/integration tests with mocks vs physical hardware validation tests that only the user can run.

## 1. Automated Mock Testing with Pytest

All hardware interfaces, serial communications, Windows-specific subsystems (PowerShell commands, registry queries, network adapters), and MQTT brokers must be testable in isolated CI environments without requiring physical hardware.

### Mocking Serial & Esptool
```python
from unittest.mock import patch, MagicMock

def test_esp32_flashing():
    mock_sub = MagicMock()
    mock_sub.returncode = 0
    with patch("subprocess.run", return_value=mock_sub):
        # Verify esptool command construction and execution
        pass
```

---

## 2. Real Hardware Verification & `HARDWARE_TESTS.md`

Physical hardware tests (WoL packet reception by NIC, cold boot from S5, physical power disconnection) cannot be validated by software tests alone.

### Rules for Hardware Tests
1. **Never mark physical hardware behavior done without explicit owner sign-off**.
2. Document every test in `HARDWARE_TESTS.md` with:
   - Test ID and Title
   - Objective & Preconditions
   - Step-by-step physical actions
   - Expected outcome & Pass/Fail status
3. *Note on BIOS*: WoL is already verified working from full shutdown on the user's Mercury H81 PC. The Test Wake flow serves as the ongoing confirmation.
