#!/usr/bin/env python3
"""
Remote PC: Secret Scanner & Kit Retirement Utility (tools/scan_secrets.py)

Finds and lists every remaining copy of secrets on the machine:
1. Audited system protected layout: C:\\ProgramData\\RemotePC\\secrets
2. Local user AppData: %LOCALAPPDATA%\\RemotePC\\secrets
3. Legacy repository secrets: ./secrets
4. Desktop manual kit folder: ~/Desktop/RemotePC_LaptopKit
5. Desktop manual kit ZIP: ~/Desktop/RemotePC_LaptopKit.zip
6. Downloads folder: ~/Downloads

Rules:
- NEVER prints the contents of secrets, pairing keys, or passwords.
- Displays file paths, sizes, timestamps, and classifications.
- Deletes ONLY the items explicitly approved by the user, one list at a time.
"""

import os
import sys
import json
import shutil
import argparse
from pathlib import Path
from typing import List, Dict, Any

WORKSPACE_DIR = Path(__file__).resolve().parent.parent


def get_scan_locations(include_system: bool = False) -> Dict[str, Path]:
    locations = {
        "Repository Workspace Store": WORKSPACE_DIR / "secrets",
        "Repository Codebase": WORKSPACE_DIR,
    }
    if include_system:
        locations.update({
            "Host Audited System Store (NexWake)": Path("C:/ProgramData/NexWake/secrets"),
            "Host Audited System Store (RemotePC Legacy)": Path("C:/ProgramData/RemotePC/secrets"),
            "Host User AppData Store (NexWake)": Path(os.environ.get("LOCALAPPDATA", "")) / "NexWake" / "secrets",
            "Host User AppData Store (RemotePC Legacy)": Path(os.environ.get("LOCALAPPDATA", "")) / "RemotePC" / "secrets",
            "Desktop Manual Kit Folder (NexWake)": Path.home() / "Desktop" / "NexWake_LaptopKit",
            "Desktop Manual Kit ZIP (NexWake)": Path.home() / "Desktop" / "NexWake_LaptopKit.zip",
            "Desktop Manual Kit Folder (Legacy)": Path.home() / "Desktop" / "RemotePC_LaptopKit",
            "Desktop Manual Kit ZIP (Legacy)": Path.home() / "Desktop" / "RemotePC_LaptopKit.zip",
            "User Downloads Folder": Path.home() / "Downloads"
        })
    return locations


def scan_secrets(include_system: bool = False) -> List[Dict[str, Any]]:
    results = []
    locations = get_scan_locations(include_system=include_system)

    for label, base_path in locations.items():
        if not base_path.exists():
            continue

        if base_path.is_file():
            # Single file (e.g. zip)
            stat = base_path.stat()
            results.append({
                "location": label,
                "path": str(base_path),
                "is_dir": False,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "classification": "Manual Kit ZIP Bundle",
                "recommended_action": "Safe to remove after laptop import"
            })
            continue

        # Directory
        try:
            for item in base_path.rglob("*"):
                if not item.is_file():
                    continue

                rel_path = str(item.relative_to(base_path)).replace("\\", "/")
                # Ignore version control, virtualenvs, cache, and test fixtures
                if any(part in rel_path for part in [".git/", ".venv/", "__pycache__", "tests/fixtures"]):
                    continue

                name_lower = item.name.lower()
                classification = None
                recommended_action = "Review"

                if "agent_credentials.json" in name_lower:
                    classification = "Active System Agent Credentials (pcagent login)"
                    recommended_action = "KEEP (Required by background SYSTEM agent)" if "ProgramData" in str(item) else "LEAK: Remove from repository"
                elif "broker_credentials.json" in name_lower:
                    classification = "Broker Credentials (plain-text JSON)"
                    recommended_action = "Remove once laptop paired and agent running" if "ProgramData" in str(item) else "LEAK: Remove from repository"
                elif "laptop_credentials.json" in name_lower:
                    classification = "Laptop Credentials (plain-text JSON)"
                    recommended_action = "Remove once imported into OS Keyring" if "AppData" in str(item) else "LEAK: Remove from repository"
                elif "pairing_info.json" in name_lower:
                    if "ProgramData" in str(item):
                        classification = "Host Master Pairing Info (v-highest)"
                        recommended_action = "KEEP (Required for password auto-sync)"
                    else:
                        classification = "User Profile Pairing Info Copy"
                        recommended_action = "Safe to remove (ProgramData copy is authoritative)"
                elif name_lower.endswith(".remotepc"):
                    classification = "Encrypted Pairing Profile (.remotepc)"
                    recommended_action = "Safe to remove after import into laptop" if "Desktop" in str(item) else "LEAK: Remove from repository"
                elif name_lower == "ca.crt":
                    classification = "Broker CA Certificate (Public)"
                    recommended_action = "Preserve 1 copy in ProgramData / Laptop AppData" if ("ProgramData" in str(item) or "AppData" in str(item)) else "LEAK: Remove from repository"
                elif name_lower == "ca.key" or name_lower.endswith(".key") or name_lower.endswith(".pem"):
                    if not any(k in name_lower for k in ["license", "readme"]):
                        classification = "Private Cryptographic Key (.key/.pem)"
                        recommended_action = "LEAK: Remove immediately from repository"

                if classification:
                    stat = item.stat()
                    results.append({
                        "location": label,
                        "path": str(item),
                        "is_dir": False,
                        "size": stat.st_size,
                        "mtime": stat.st_mtime,
                        "classification": classification,
                        "recommended_action": recommended_action
                    })

        except PermissionError:
            results.append({
                "location": label,
                "path": str(base_path),
                "is_dir": True,
                "size": 0,
                "mtime": 0,
                "classification": "Locked Protected Directory (Audited Administrators/SYSTEM ACL)",
                "recommended_action": "KEEP (Active hardened storage)"
            })
        except Exception as e:
            pass

    return results


def print_scan_report(results: List[Dict[str, Any]]):
    import time
    print("==========================================================================================")
    print(" Remote PC: Secret & Legacy Kit Audit Report")
    print("==========================================================================================")
    print(f"Total sensitive items detected: {len(results)}\n")

    current_loc = ""
    for idx, item in enumerate(results, start=1):
        if item["location"] != current_loc:
            current_loc = item["location"]
            print(f"\n[{current_loc}]")
            print("-" * 90)

        mtime_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["mtime"])) if item["mtime"] else "N/A"
        size_str = f"{item['size']:,} bytes" if item["size"] else "Directory"

        print(f"  {idx}. {item['path']}")
        print(f"     Type   : {item['classification']}")
        print(f"     Size   : {size_str} | Modified: {mtime_str}")
        print(f"     Action : {item['recommended_action']}")

    print("\n" + "=" * 90)


def main():
    parser = argparse.ArgumentParser(description="Remote PC Secret & Kit Scanner")
    parser.add_argument("--purge", action="store_true", help="Interactive prompt to purge removable secrets")
    parser.add_argument("--delete", help="Specific file path to delete upon confirmation")
    parser.add_argument("--system", action="store_true", help="Scan external OS stores (ProgramData, AppData, Desktop)")
    args = parser.parse_args()

    results = scan_secrets(include_system=args.system)
    print_scan_report(results)

    if args.delete:
        target = Path(args.delete)
        if not target.exists():
            print(f"[Error] Target not found: {target}")
            return
        ans = input(f"Are you sure you want to delete '{target}'? (y/N): ").strip().lower()
        if ans == "y":
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
            print(f"✓ Deleted: {target}")

    elif args.purge:
        removable = [r for r in results if "remove" in r["recommended_action"].lower()]
        print(f"\n{len(removable)} removable file(s) identified.")
        for item in removable:
            ans = input(f"Delete '{item['path']}'? (y/N): ").strip().lower()
            if ans == "y":
                p = Path(item["path"])
                try:
                    if p.is_dir():
                        shutil.rmtree(p)
                    else:
                        p.unlink()
                    print(f"  ✓ Deleted {p}")
                except Exception as e:
                    print(f"  [Error] Could not delete {p}: {e}")


if __name__ == "__main__":
    main()
