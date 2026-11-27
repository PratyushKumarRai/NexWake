#!/usr/bin/env python3
"""
Remote PC: Store RustDesk Password in OS Keyring (laptop/save_password.py)
Prompts for the permanent password using a hidden prompt (getpass)
and saves it into the local OS credential store (keyring).
The password is never stored in plain text or written to disk.
"""

import sys
import getpass

KEYRING_SERVICE = "NexWake_RustDesk"

def main():
    print("=================================================================")
    print(" Remote PC: Secure Password Storage (OS Credential Store)")
    print("=================================================================")
    print("Enter the permanent password shown on your PC's screen.")
    print("Note: Keystrokes will NOT be shown on screen for security.\n")

    try:
        password = getpass.getpass("Enter RustDesk Permanent Password: ").strip()
    except (KeyboardInterrupt, EOFError):
        print("\n[Cancelled]")
        sys.exit(1)

    if not password:
        print("[Error] Password cannot be empty.")
        sys.exit(1)

    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, "default", password)
        print("\n✓ Password successfully stored in OS Credential Manager (keyring)!")
        print("  Service: " + KEYRING_SERVICE)
        print("  Key:     default")
        print("=================================================================\n")
    except Exception as e:
        print(f"\n[Error] Failed to store password in keyring: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
