---
name: ui-design-system
description: >-
  Design system specifications, component architecture, styling guidelines,
  and plain-language UX rules for the Remote PC PySide6 applications.
---

# UI Design System & UX Guidelines

This skill enforces visual consistency, responsiveness, accessibility, and plain-language communication across both `pc_agent` and `laptop` applications.

## 1. Design Philosophy & Language Rules

1. **One Glance State Recognition**: At any instant, the user must immediately understand the status of their PC and the ESP32.
2. **One Primary Action**: The main action button dynamically adapts to the current state.
3. **No Unexplained Jargon**:
   - Use plain language: "Waking up", "Online", "Shut down", "Not responding".
   - Avoid low-level technical terms in user-facing status messages (e.g., do not say "ARP lookup failed" or "ACPI D3 state error"; say "PC is not responding to wake signal. Check that power cable is connected and Ethernet link light is on.").
4. **Actionable Errors**: Every error dialog and inline alert must answer two questions:
   - What happened?
   - What should I do next?
5. **No Color-Alone States**: Every color (green, amber, red, grey) must always be paired with an icon and an explicit text label.

---

## 2. Core UI Components (`ui/` package)

Both applications share reusable widgets from the `ui/` package:

### 1. `StatusPill`
A rounded badge indicating device state:
- **Online / On**: Green dot/check icon + text "On"
- **Offline / Off**: Grey moon/power icon + text "Off"
- **Waking up**: Amber pulsing/spinner icon + text "Waking up"
- **Not responding**: Red exclamation icon + text "Not responding"
- **Can't wake**: Amber shield icon + text "Can't wake: ESP32 offline"

### 2. `StatCard`
Card container for dashboard telemetry (shown when PC is On):
- Title (e.g. "CPU Load", "RAM Usage", "Uptime")
- Large metric value (e.g. "14%", "4.2 GB", "3h 12m")
- Subtitle / context (e.g. "4 cores active", "16 GB total")
- When PC is Off, cards smoothly collapse or display "Off, last seen <timestamp>".

### 3. Dynamic Primary Action Button (Laptop Dashboard)
The primary button changes label, style, and behavior based on state:
- **PC is Off**: "Wake and connect"
- **PC is Waking**: "Cancel" (with 3-step progress bar and elapsed timer):
  1. Sending wake signal (ESP32)
  2. Waiting for PC to boot (Heartbeat check)
  3. Starting RustDesk session
- **PC is On**: "Connect" (launches RustDesk)
- **PC is Not Responding**: "Try wake anyway" + hint banner
- **ESP32 is Offline**: Disabled or warns "ESP32 is offline — wake packet cannot be delivered".

---

## 3. Themes and Styling (QSS)

- **System Theme Matching**: Dynamically track system light and dark themes using `QPalette` / OS theme notifications.
- **Single QSS Engine**: Maintain a shared stylesheet with variable token substitution:
  - Background, Card Background, Primary Accent, Text Primary, Text Muted, Border, Success, Warning, Danger.
- **High-DPI & SVGs**: All icons are loaded as vector SVGs (`QSvgRenderer` / `QIcon`).
