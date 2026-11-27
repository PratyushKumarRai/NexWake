---
name: remote-session-launch
description: >-
  Specifications and command verification protocols for launching remote sessions:
  RustDesk integration, CLI verification rules, password security, and OS credential storage via keyring.
---

# Remote Session Launch Guidelines (RustDesk Only)

This skill governs the integration, configuration, and invocation of RustDesk for remote desktop sessions.

> [!IMPORTANT]
> **Strict Tool Isolation**: RustDesk is the sole remote desktop solution for this project. No RDP, `mstsc.exe`, or virtual private network tunnels (e.g. Tailscale) are used. RustDesk traverses NAT and firewalls via its rendezvous servers.

---

## 1. RustDesk CLI Verification & Specifications

All CLI parameters have been verified against official RustDesk documentation and command-line behavior:

| CLI Option | Verified Behavior | Usage in Remote PC |
| :--- | :--- | :--- |
| `rustdesk.exe --get-id` | Retrieves and outputs local workstation's RustDesk ID. | Used by PC Agent to read local ID. *Note*: Windows GUI apps detach console stdout; must pipe through PowerShell (`rustdesk.exe --get-id \| Out-String`) or read output via subprocess pipe. |
| `rustdesk.exe --password <secret>` | Sets a static, permanent password for unattended access on the workstation. | Used by PC Agent during initial setup wizard to assign a strong random permanent password. |
| `rustdesk.exe <REMOTE_ID>` | Launches the client and opens a connection window targeting the remote ID. | Used by Laptop Dashboard to launch the session when PC is On. |
| `rustdesk://<REMOTE_ID>` | Windows URL Protocol Handler equivalent to launching the executable with ID. | Supported as an alternate launch method if RustDesk is registered in the Windows registry. |

### CLI Connection Parameter Limitation & Fallback
Official RustDesk documentation confirms that `--password` is used to configure the *host's* permanent password, but passing a remote password directly on the client connection command line (e.g. `rustdesk <id> --password <pw>`) is **not** an officially supported or documented client parameter.
- **Fallback Strategy**:
  1. The Laptop Dashboard retrieves the remote PC's permanent password from the local OS credential store via Python's `keyring` package.
  2. When the user clicks "Connect", the Laptop Dashboard launches `rustdesk.exe <REMOTE_ID>`.
  3. The dashboard places the password on the system clipboard with an unobtrusive toast notification ("Password copied to clipboard — press Ctrl+V to connect") or pre-populates RustDesk's local client peer cache if accessible.

---

## 2. PC Agent: Setup, ID Detection & Pairing

1. **Installation Detection**:
   - Check standard paths: `%ProgramFiles%\RustDesk\rustdesk.exe`, `%LocalAppData%\Programs\RustDesk\rustdesk.exe`, or system `PATH`.
   - If missing, offer official installer from `rustdesk.com` / GitHub releases.
   - Display the SHA-256 file hash to the user for explicit approval before running the installer.
2. **Password Generation & Assignment**:
   - Generate a cryptographically strong, random 16-character alphanumeric password (`secrets.token_urlsafe(12)`).
   - Execute `rustdesk.exe --password <generated_password>`.
3. **Retrieving Host ID**:
   - Execute `rustdesk.exe --get-id` and parse the numeric ID.
4. **"Pair Laptop" Screen**:
   - Present the detected RustDesk ID and the generated password with individual "Copy" buttons and a QR code / clear instructions for entering them once into the Laptop Dashboard.
5. **Zero-Password Over MQTT Rule**:
   - The PC Agent heartbeat JSON may include `"rustdesk_id": "<id>"`.
   - The PC Agent must **NEVER** publish the password over MQTT or save it in plain text logs.

---

## 3. Laptop Dashboard: Credential Storage & Session Launch

1. **Secure Storage via `keyring`**:
   - Store the remote PC's RustDesk ID and permanent password in the OS credential store (Windows Credential Manager / macOS Keychain / Linux SecretService) using Python `keyring`:
     ```python
     import keyring

     SERVICE_NAME = "RemotePC_RustDesk"
     keyring.set_password(SERVICE_NAME, pc_device_id, secret_password)
     ```
2. **Session Launch**:
   - Verify `rustdesk.exe` exists on the laptop.
   - Launch detached subprocess:
     ```python
     subprocess.Popen([rustdesk_path, str(rustdesk_id)], close_fds=True)
     ```
