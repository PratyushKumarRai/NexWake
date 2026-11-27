# Contributing to NexWake

Thank you for contributing to NexWake! NexWake is designed to provide secure, dependable hardware wake and remote desktop access. To ensure stability and security, please follow these guidelines:

## 1. Development & Architectural Standards

1. **Zero Hardcoded Secrets or Personal Data**:
   - Never commit real IP addresses, server domains, MAC addresses, device IDs, or passwords.
   - Use dynamic random IDs and template files (`config.example.json`).
2. **Strict Concurrency Model**:
   - Never block the Qt GUI thread. All network operations, serial communications, and subprocesses must be run in background worker threads using Qt signals.
3. **Cross-Platform Abstraction**:
   - OS-specific logic must sit behind abstract interfaces (e.g., `WakeConfigurator` for system power settings, `platform/` for laptop desktop operations).
   - Never claim support for an OS that has not been physically validated.
4. **Subprocess & Registry Mocking**:
   - All Windows-specific calls (PowerShell, `winreg`, `esptool`, `rustdesk`) must be fully mockable in unit tests.
   - All tests in `tests/` must pass in CI environments without administrative elevation.

---

## 2. Hardware Testing Protocol

- Automated tests can verify logic, packet construction, and JSON parsing, but **cannot** verify physical motherboard power states or router packet delivery.
- If a change affects hardware behavior (Wake-on-LAN, ESP32 Wi-Fi reconnect, physical power state detection):
  - Do not mark the task complete based on assumptions.
  - Add or update the corresponding test in `HARDWARE_TESTS.md`.
  - Validate the behavior on physical hardware.

---

## 3. Pull Request Requirements

- All existing and new pytest tests must pass: `pytest tests/`.
- Commit messages should be descriptive and reference the relevant milestone or component (`[firmware]`, `[pc_agent]`, `[laptop]`, `[server]`).
- Do not introduce new dependencies without prior approval.
