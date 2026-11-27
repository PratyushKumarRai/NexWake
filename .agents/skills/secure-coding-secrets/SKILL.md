---
name: secure-coding-secrets
description: >-
  Security rules for credential isolation, git secret prevention, log sanitization,
  OS keyring usage, and zero plain-text password transit.
---

# Secure Coding & Secrets Management Guidelines

This skill enforces strict security hygiene across the codebase, configuration files, and network traffic.

## 1. Zero-Secret Repository Rule & Open-Source Hygiene

- **No Personal Values in the Repository**:
  - Never commit real IP addresses, server domains, MAC addresses, device IDs, or Wi-Fi credentials.
  - The default configuration generates a random device ID (e.g. `f"remote-pc-{secrets.token_hex(3)}"`) if none is provided.
  - Provide only sanitized template files (`config.example.json`).
  - Active configuration files (`config.json`, `*.key`, `*.pem`) must be ignored in `.gitignore`.

---

## 2. Password Transit Isolation

- **RustDesk Passwords Never Travel Over MQTT**:
  - The PC Agent heartbeat JSON may transmit the public `"rustdesk_id": "123456789"`.
  - The permanent password assigned to the PC is displayed once during local pairing on the PC's monitor.
  - On the laptop, the password is saved into the local operating system's credential store via the `keyring` package.
  - No password payload may ever be published to an MQTT topic.

---

## 3. Log Sanitization

Loggers must filter out sensitive fields (`password`, `wifi_pass`, `token`, `secret`, `key`):
```python
import re, logging

class SecretFilter(logging.Filter):
    PATTERNS = [
        (re.compile(r'("?password"?\s*[:=]\s*")[^"]+(")'), r'\1******\2'),
        (re.compile(r'("?wifi_pass"?\s*[:=]\s*")[^"]+(")'), r'\1******\2'),
    ]
    def filter(self, record):
        if isinstance(record.msg, str):
            for pattern, repl in self.PATTERNS:
                record.msg = pattern.sub(repl, record.msg)
        return True
```
