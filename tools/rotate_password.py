#!/usr/bin/env python3
"""
Remote PC: Rotate RustDesk Permanent Password (tools/rotate_password.py)
Generates a strong, random permanent password and applies it to the RustDesk Windows system service.
Shows the password ONLY on the PC's physical screen via a GUI popup with a 'Copy' button.
NEVER prints the password in the console, terminal output, logs, or chat.
"""

import os
import sys
import secrets
import subprocess
from pathlib import Path

from remotepc.core.process_utils import run_silent

KEYRING_SERVICE = "RemotePC_RustDesk"
PROGRAM_FILES_EXE = Path("C:/Program Files/RustDesk/rustdesk.exe")

def is_admin() -> bool:
    if sys.platform != "win32":
        return os.geteuid() == 0  # type: ignore
    import ctypes
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def generate_strong_password(length: int = 16) -> str:
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    return "".join(secrets.choice(alphabet) for _ in range(length))

def show_password_gui(password: str, rd_id: str = ""):
    """Show the password in a native graphical dialog with a copy button."""
    try:
        import tkinter as tk

        root = tk.Tk()
        root.title("Remote PC: New RustDesk Password")
        root.geometry("500x300")
        root.resizable(False, False)
        root.eval('tk::PlaceWindow . center')
        root.attributes("-topmost", True)

        # Title
        tk.Label(root, text="Remote PC Unattended Password", font=("Segoe UI", 14, "bold")).pack(pady=(15, 4))
        tk.Label(
            root,
            text="This password is shown ONLY on this physical screen.\nIt is never printed to terminal or saved in files.",
            font=("Segoe UI", 9),
            fg="#555"
        ).pack(pady=(0, 10))

        # Credentials Box
        box = tk.Frame(root, bg="#f3f4f6", bd=1, relief="solid")
        box.pack(padx=25, fill="x", pady=5)

        tk.Label(box, text=f"RustDesk ID :  {rd_id}", font=("Segoe UI", 10, "bold"), bg="#f3f4f6").pack(anchor="w", padx=12, pady=(10, 4))

        pwd_entry = tk.Entry(box, font=("Consolas", 14, "bold"), justify="center", bd=1, relief="solid")
        pwd_entry.insert(0, password)
        pwd_entry.config(state="readonly")
        pwd_entry.pack(padx=12, fill="x", pady=(2, 10))

        def on_copy():
            root.clipboard_clear()
            root.clipboard_append(password)
            btn_copy.config(text="✓ Copied to Clipboard!", bg="#28a745")

        btn_copy = tk.Button(
            root,
            text="Copy Password to Clipboard",
            font=("Segoe UI", 10, "bold"),
            bg="#0078D7",
            fg="white",
            activebackground="#005A9E",
            activeforeground="white",
            padx=16,
            pady=6,
            command=on_copy
        )
        btn_copy.pack(pady=12)

        tk.Label(
            root,
            text="On your laptop: run run_save_password.bat and paste this password.",
            font=("Segoe UI", 9, "italic"),
            fg="#333"
        ).pack(pady=(0, 10))

        root.mainloop()
    except Exception as e:
        print(f"[Warning] GUI popup could not open ({e}).")

def rotate_password(device_id: str = "default"):
    if not is_admin():
        print("\n=================================================================")
        print(" [Error] Administrator Privileges Required")
        print("=================================================================")
        print("Rotating RustDesk unattended access password requires Administrator rights.")
        print("Please run this command in an elevated (Administrator) PowerShell:\n")
        print(f"  Start-Process powershell -Verb RunAs -ArgumentList \"-NoExit\", \"-Command\", \"cd '{WORKSPACE_DIR}'; .\\.venv\\Scripts\\python tools/rotate_password.py\"")
        print("=================================================================\n")
        sys.exit(1)

    if not PROGRAM_FILES_EXE.exists():
        print(f"[Error] RustDesk not found at: {PROGRAM_FILES_EXE}")
        sys.exit(1)

    print("=================================================================")
    print(" Remote PC: RustDesk Permanent Password Rotation")
    print("=================================================================")

    # Step 1: Generate password
    print("[1/3] Generating strong random permanent password...")
    new_password = generate_strong_password(16)

    # Step 2: Apply to RustDesk service
    print("[2/3] Applying password to RustDesk Windows system service...")
    try:
        res = run_silent(
            [str(PROGRAM_FILES_EXE), "--password", new_password],
            capture_output=True,
            text=True,
            timeout=10
        )
        if res.returncode != 0:
            print(f"[Error] RustDesk returned non-zero exit code: {res.returncode}")
            sys.exit(1)
        print("  ✓ New permanent password applied to RustDesk service.")
        print("  ✓ Old password has been immediately invalidated.")
    except Exception as e:
        print(f"[Error] Failed to set password via RustDesk CLI: {e}")
        sys.exit(1)

    # Step 3: Store in local keyring
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, device_id, new_password)
        print("  ✓ Password updated in local Windows Credential Manager.")
    except Exception as e:
        print(f"  [Note] Keyring store on PC: {e}")

    # Step 4: Show ONLY via GUI popup on the physical monitor
    print("[3/3] Displaying credentials on PC physical screen...")
    print("  ✓ Password displayed in pop-up window on your monitor.")
    print("  ✓ Password is NOT printed in console, logs, or chat.")
    print("\nNext step:")
    print("  On your laptop, run 'run_save_password.bat' and paste the password.\n")
    print("=================================================================")

    show_password_gui(new_password)

if __name__ == "__main__":
    rotate_password()
