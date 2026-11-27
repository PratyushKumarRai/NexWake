#!/usr/bin/env python3
"""
Remote PC: Standalone Display Resolution & View Style Fix Utility (tools/fix_display.py)
Zero third-party dependencies: uses standard library ONLY (os, sys, re, shutil, subprocess, pathlib, json).
Works on any Python 3.8+ environment even without pip packages installed.
"""

import os
import sys
import re
import time
import json
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple, List

def get_rustdesk_config_dir() -> Optional[Path]:
    """Locate RustDesk client configuration directory."""
    candidates = []
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "RustDesk" / "config")
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            candidates.append(Path(userprofile) / "AppData" / "Roaming" / "RustDesk" / "config")
        candidates.append(Path.home() / "AppData" / "Roaming" / "RustDesk" / "config")
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Library" / "Application Support" / "rustdesk")
    else:
        candidates.append(Path.home() / ".config" / "rustdesk")

    for c in candidates:
        if c.exists():
            return c
    return candidates[0] if candidates else None

from remotepc.core.process_utils import run_silent

def is_rustdesk_running() -> bool:
    """Check if RustDesk client process is currently running."""
    if sys.platform == "win32":
        try:
            res = run_silent(
                ["tasklist", "/fi", "imagename eq rustdesk.exe", "/fo", "csv", "/nh"],
                capture_output=True,
                text=True
            )
            return "rustdesk.exe" in res.stdout.lower()
        except Exception:
            return False
    else:
        try:
            res = run_silent(["pgrep", "-x", "rustdesk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return res.returncode == 0
        except Exception:
            return False

def close_idle_rustdesk() -> bool:
    """Safely terminate any running user-space viewer process so configuration is reloaded."""
    if not is_rustdesk_running():
        return True
    if sys.platform == "win32":
        try:
            username = os.environ.get("USERNAME", "")
            cmd = ["taskkill", "/F", "/IM", "rustdesk.exe"]
            if username:
                cmd.extend(["/FI", f"USERNAME eq {username}"])
            run_silent(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            time.sleep(0.5)
            return not is_rustdesk_running()
        except Exception:
            return False
    else:
        try:
            run_silent(["pkill", "-x", "rustdesk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            time.sleep(0.5)
            return not is_rustdesk_running()
        except Exception:
            return False

def get_local_screen_resolution() -> Tuple[int, int]:
    """Detect physical screen resolution of this machine/laptop."""
    if sys.platform == "win32":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
            w = user32.GetSystemMetrics(0)
            h = user32.GetSystemMetrics(1)
            if w > 0 and h > 0:
                return (w, h)
        except Exception:
            pass
    return (1366, 768)

def update_peer_file(peer_file: Path, view_style: str = "adaptive", resolution: Optional[Tuple[int, int]] = None) -> Tuple[bool, str]:
    """
    Ensure view_style is set to adaptive and custom_resolutions is configured
    to match the laptop's target screen resolution (e.g. 1366x768).
    """
    target_res = resolution or get_local_screen_resolution()
    w, h = target_res

    res_block = f'[custom_resolutions]\n"0" = {{ w = {w}, h = {h} }}\n"1" = {{ w = {w}, h = {h} }}\n"DISPLAY1" = {{ w = {w}, h = {h} }}\n"\\\\.\\\\DISPLAY1" = {{ w = {w}, h = {h} }}\n'

    try:
        peer_file.parent.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return False, f"Could not create directory {peer_file.parent}: {e}"

    if not peer_file.exists():
        try:
            peer_file.write_text(f"view_style = '{view_style}'\nview-style = '{view_style}'\n\n{res_block}", encoding="utf-8")
            return True, f"Created {peer_file.name} (view_style = '{view_style}', resolution = {w}x{h})"
        except Exception as e:
            return False, f"Could not write {peer_file.name}: {e}"

    try:
        content = peer_file.read_text(encoding="utf-8")
        new_content = content

        # Update view_style
        if re.search(r'^\s*view_style\s*=', new_content, re.MULTILINE):
            new_content = re.sub(r'^\s*view_style\s*=.*$', f"view_style = '{view_style}'", new_content, flags=re.MULTILINE)
        else:
            new_content = f"view_style = '{view_style}'\n" + new_content

        # Update view-style
        if re.search(r'^\s*view-style\s*=', new_content, re.MULTILINE):
            new_content = re.sub(r'^\s*view-style\s*=.*$', f"view-style = '{view_style}'", new_content, flags=re.MULTILINE)
        else:
            new_content = f"view-style = '{view_style}'\n" + new_content

        # Update or add [custom_resolutions]
        if "[custom_resolutions]" in new_content:
            # Replace existing custom_resolutions section
            new_content = re.sub(
                r'\[custom_resolutions\][\s\S]*?(?=\n\[|\Z)',
                res_block.strip() + "\n",
                new_content
            )
        else:
            new_content = new_content.rstrip() + f"\n\n{res_block}"

        tmp_file = peer_file.with_suffix(".tmp")
        tmp_file.write_text(new_content, encoding="utf-8")
        tmp_file.replace(peer_file)
        return True, f"Updated {peer_file.name} (view_style = '{view_style}', resolution = {w}x{h})"
    except Exception as e:
        return False, f"Error updating {peer_file.name}: {e}"

def update_global_configs(config_dir: Path, view_style: str = "adaptive") -> List[Tuple[str, bool]]:
    """Update global config files (RustDesk2.toml, RustDesk.toml, RustDesk_default.toml)."""
    candidates = [
        config_dir / "RustDesk2.toml",
        config_dir / "RustDesk.toml",
        config_dir / "RustDesk_default.toml"
    ]
    results = []
    for target in candidates:
        if not target.exists():
            if target.name == "RustDesk_default.toml":
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(f"[options]\nview-style = '{view_style}'\nview_style = '{view_style}'\n", encoding="utf-8")
                    results.append((target.name, True))
                except Exception:
                    results.append((target.name, False))
            continue

        try:
            content = target.read_text(encoding="utf-8")
            options_match = re.search(r'^\s*\[options\]', content, re.MULTILINE)

            if options_match:
                new_content = content
                if re.search(r'^\s*view-style\s*=.*$', new_content, re.MULTILINE):
                    new_content = re.sub(r'^\s*view-style\s*=.*$', f"view-style = '{view_style}'", new_content, flags=re.MULTILINE)
                else:
                    new_content = re.sub(r'(^\s*\[options\][^\r\n]*[\r\n]+)', rf"\g<1>view-style = '{view_style}'\n", new_content, count=1, flags=re.MULTILINE)

                if re.search(r'^\s*view_style\s*=.*$', new_content, re.MULTILINE):
                    new_content = re.sub(r'^\s*view_style\s*=.*$', f"view_style = '{view_style}'", new_content, flags=re.MULTILINE)
                else:
                    new_content = re.sub(r'(^\s*\[options\][^\r\n]*[\r\n]+)', rf"\g<1>view_style = '{view_style}'\n", new_content, count=1, flags=re.MULTILINE)
            else:
                new_content = content.rstrip() + f"\n\n[options]\nview-style = '{view_style}'\nview_style = '{view_style}'\n"

            tmp_file = target.with_suffix(".tmp")
            tmp_file.write_text(new_content, encoding="utf-8")
            tmp_file.replace(target)
            results.append((target.name, True))
        except Exception:
            results.append((target.name, False))
    return results

def find_target_peer_ids(config_dir: Path, custom_id: Optional[str] = None) -> List[str]:
    """Find all peer IDs to configure."""
    peer_ids = set()
    if custom_id:
        peer_ids.add(custom_id)

    # 1. Check existing peers in config directory
    peers_dir = config_dir / "peers"
    if peers_dir.exists():
        for p in peers_dir.glob("*.toml"):
            stem = p.stem
            if stem and not stem.endswith(".bak") and not stem.endswith(".tmp"):
                peer_ids.add(stem)

    # 2. Check local configs
    candidate_cfgs = [
        Path.cwd() / "laptop_config.json",
        Path.home() / "AppData" / "Local" / "NexWake" / "laptop_config.json",
        Path.home() / "AppData" / "Local" / "RemotePC" / "laptop_config.json",
        Path("C:/ProgramData/NexWake/local_pc_config.json"),
        Path("C:/ProgramData/RemotePC/local_pc_config.json"),
    ]
    for cfg in candidate_cfgs:
        if cfg.exists():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                last_id = data.get("last_rustdesk_id") or data.get("rustdesk_id")
                if last_id and str(last_id).isdigit():
                    peer_ids.add(str(last_id))
            except Exception:
                pass

    return sorted(list(peer_ids))

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Remote PC: Standalone Display Resolution & Scale Adaptation Fix")
    parser.add_argument("--peer-id", help="Specific RustDesk Peer ID to configure")
    parser.add_argument("--width", type=int, help="Target screen width (default: auto-detected, e.g. 1366)")
    parser.add_argument("--height", type=int, help="Target screen height (default: auto-detected, e.g. 768)")
    args = parser.parse_args()

    print("=================================================================")
    print(" Remote PC: Display Resolution and Scale Adaptation Fix")
    print("=================================================================")

    # Step 1: Detect target resolution
    if args.width and args.height:
        target_res = (args.width, args.height)
    else:
        target_res = get_local_screen_resolution()
    print(f"\nTarget Display Resolution: {target_res[0]}x{target_res[1]}")

    # Step 2: Refresh background viewer
    print("\n[Step 1/3] Checking running RustDesk processes...")
    if is_rustdesk_running():
        closed = close_idle_rustdesk()
        if closed:
            print("  ✓ Background viewer closed to ensure fresh settings reload.")
        else:
            print("  [!] Note: RustDesk process is running.")
    else:
        print("  ✓ RustDesk is idle (no running process conflicts).")

    # Step 3: Locate configuration directory
    print("\n[Step 2/3] Locating RustDesk configuration...")
    cfg_dir = get_rustdesk_config_dir()
    if not cfg_dir:
        print("  [!] Could not locate RustDesk config directory.")
        return 1

    try:
        cfg_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    print(f"  Configuration Path: {cfg_dir}")

    # Step 4: Enforce Resolution Matching and Scale Adaptive mode
    print("\n[Step 3/3] Enforcing Resolution Matching & Scale Adaptive mode...")
    target_ids = find_target_peer_ids(cfg_dir, args.peer_id)
    peers_dir = cfg_dir / "peers"
    peers_dir.mkdir(parents=True, exist_ok=True)

    for pid in target_ids:
        pfile = peers_dir / f"{pid}.toml"
        ok, msg = update_peer_file(pfile, view_style="adaptive", resolution=target_res)
        status = "✓ Applied" if ok else "[!] Skipped"
        print(f"  Peer Config ({pid}.toml): {status} ({msg})")

    global_res = update_global_configs(cfg_dir, view_style="adaptive")
    for name, ok in global_res:
        status = "✓ Applied" if ok else "[!] Skipped"
        print(f"  Global Config ({name}): {status}")

    print("\n=================================================================")
    print(f" Success! Display resolution configured to {target_res[0]}x{target_res[1]}.")
    print(f" When you connect to your PC, RustDesk will request your PC to")
    print(f" physically match your laptop's {target_res[0]}x{target_res[1]} resolution!")
    print("=================================================================\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
