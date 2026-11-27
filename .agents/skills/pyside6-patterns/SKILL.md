---
name: pyside6-patterns
description: >-
  Architecture patterns for PySide6 GUI development in Remote PC: thread safety, QThread worker pattern,
  system tray lifecycle, cross-platform platform/ abstraction, and responsive state design.
---

# PySide6 Architecture & Cross-Platform Patterns

This skill outlines the architectural rules and concurrency models for the PySide6 client applications.

## 1. Cross-Platform Abstraction: `platform/` Layer

The Laptop Dashboard must run across Windows, macOS, and Linux. All OS-specific functionality (credential storage via keyring, process launching, system tray quirks, power hooks) must reside in a `platform/` package:

```text
laptop/
├── platform/
│   ├── base.py       # PlatformBase abstract class
│   ├── windows.py    # Windows implementation (tested)
│   ├── macos.py      # macOS implementation (best effort / untested)
│   └── linux.py      # Linux implementation (best effort / untested)
```

> [!NOTE]
> Never claim support for an operating system that has not been physically tested. In UI about screens and logs, explicitly mark macOS and Linux as:  
> *"Experimental / Community Tested — Windows is the verified platform for v1."*

---

## 2. Zero UI Thread Blocking

All network communication (MQTT, serial communication with ESP32), process launches, and registry modifications must occur inside background `QThread` or `QThreadPool` workers:

```python
from PySide6.QtCore import QObject, QThread, Signal

class MqttWorker(QObject):
    state_changed = Signal(str, str) # state, details
    message_received = Signal(dict)

    def __init__(self, config):
        super().__init__()
        self.config = config

    def run(self):
        # Non-blocking network loop
        pass
```

---

## 3. System Tray Lifecycle (`pc_agent`)

- The PC Agent runs as an unattended background service or minimized tray tool.
- Closing the window intercept `closeEvent`:
  ```python
  def closeEvent(self, event):
      if not self._force_quit:
          event.ignore()
          self.hide()
      else:
          event.accept()
  ```
- Context menu: "Open Dashboard", "Pause Reporting", "Quit".
