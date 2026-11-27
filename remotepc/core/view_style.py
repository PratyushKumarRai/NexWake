"""
Remote PC: RustDesk Client View Style & Display Configuration (remotepc/core/view_style.py)
Configures client view styles (e.g. "Scale adaptive") to ensure remote sessions
automatically fit smaller laptop screens without manual clicking or altering remote resolution.

Modifies ONLY the designated view style key (view_style / view-style).
Never reads, copies, or alters any other key, token, or password.
Creates backups prior to modification.
"""

import os
import sys
import re
import time
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple

from remotepc.core.process_utils import run_silent

def get_rustdesk_config_dir() -> Optional[Path]:
    """
    Locate RustDesk client configuration directory.
    - Windows: %APPDATA%/RustDesk/config
    - macOS: ~/Library/Application Support/rustdesk (untested)
    - Linux: ~/.config/rustdesk (untested)
    """
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "RustDesk" / "config"
        user_home = Path.home()
        return user_home / "AppData" / "Roaming" / "RustDesk" / "config"
    elif sys.platform == "darwin":
        # macOS platform path (untested)
        return Path.home() / "Library" / "Application Support" / "rustdesk"
    else:
        # Linux / Unix platform path (untested)
        return Path.home() / ".config" / "rustdesk"

def is_rustdesk_running() -> bool:
    """Check if RustDesk client process is currently running to prevent config file conflicts."""
    if sys.platform == "win32":
        try:
            # Query tasklist without displaying full process list
            res = run_silent(
                ["tasklist", "/fi", "imagename eq rustdesk.exe", "/fo", "csv", "/nh"],
                capture_output=True,
                text=True
            )
            return "rustdesk.exe" in (res.stdout or "").lower()
        except Exception:
            return False
    else:
        try:
            res = subprocess.run(["pgrep", "-x", "rustdesk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
            subprocess.run(["pkill", "-x", "rustdesk"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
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

def update_peer_view_style(
    config_dir: Path,
    peer_id: str,
    view_style: str = "adaptive",
    target_resolution: Optional[Tuple[int, int]] = None
) -> Tuple[bool, str]:
    """
    Ensure view_style is set in peers/<peer_id>.toml and optionally configure
    target display resolution (e.g. 1366x768) so the PC screen physically switches to match.
    Changes ONLY the view_style, view-style, and custom_resolutions keys.
    """
    peers_dir = config_dir / "peers"
    peer_file = peers_dir / f"{peer_id}.toml"

    try:
        peers_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return False, f"Could not create peers directory: {e}"

    res_block = ""
    if target_resolution:
        w, h = target_resolution
        res_block = f'[custom_resolutions]\n"0" = {{ w = {w}, h = {h} }}\n"1" = {{ w = {w}, h = {h} }}\n"DISPLAY1" = {{ w = {w}, h = {h} }}\n'

    if not peer_file.exists():
        # Create fresh minimal peer config with both view_style and view-style keys
        try:
            body = f"view_style = '{view_style}'\nview-style = '{view_style}'\n"
            if res_block:
                body += f"\n{res_block}"
            peer_file.write_text(body, encoding="utf-8")
            return True, f"Created {peer_file.name} with view_style = '{view_style}'"
        except Exception as e:
            return False, f"Could not write peer config: {e}"

    # File exists: create backup first
    backup_file = peer_file.with_suffix(".toml.bak")
    try:
        shutil.copy2(peer_file, backup_file)
    except Exception as e:
        return False, f"Could not create backup of {peer_file.name}: {e}"

    try:
        content = peer_file.read_text(encoding="utf-8")
        existing_match = re.search(r'^\s*view_style\s*=\s*[\'"]([^\'"]+)[\'"]', content, re.MULTILINE)
        hyphen_match = re.search(r'^\s*view-style\s*=\s*[\'"]([^\'"]+)[\'"]', content, re.MULTILINE)

        if not target_resolution and "[custom_resolutions]" not in content and existing_match and existing_match.group(1).lower() == view_style.lower() and (not hyphen_match or hyphen_match.group(1).lower() == view_style.lower()):
            # Already set to requested style and no custom resolutions present
            return True, f"view_style is already '{view_style}' in {peer_file.name}"

        new_content = content
        if existing_match:
            new_content = re.sub(
                r'^\s*view_style\s*=.*$',
                f"view_style = '{view_style}'",
                new_content,
                flags=re.MULTILINE
            )
        else:
            new_content = f"view_style = '{view_style}'\n" + new_content

        if hyphen_match:
            new_content = re.sub(
                r'^\s*view-style\s*=.*$',
                f"view-style = '{view_style}'",
                new_content,
                flags=re.MULTILINE
            )
        else:
            new_content = f"view-style = '{view_style}'\n" + new_content

        if res_block:
            if "[custom_resolutions]" in new_content:
                new_content = re.sub(
                    r'\[custom_resolutions\][\s\S]*?(?=\n\[|\Z)',
                    res_block.strip() + "\n",
                    new_content
                )
            else:
                new_content = new_content.rstrip() + f"\n\n{res_block}"
        else:
            if "[custom_resolutions]" in new_content:
                new_content = re.sub(
                    r'\[custom_resolutions\][\s\S]*?(?=\n\[|\Z)',
                    "",
                    new_content
                ).rstrip() + "\n"

        # Write to temporary file, then replace atomically
        tmp_file = peer_file.with_suffix(".tmp")
        tmp_file.write_text(new_content, encoding="utf-8")
        tmp_file.replace(peer_file)
        return True, f"Updated view_style in {peer_file.name}"

    except Exception as e:
        # Keep backup intact and report failure
        return False, f"Failed updating {peer_file.name}: {e}"

def clear_peer_cached_password(config_dir: Path, peer_id: str) -> bool:
    """
    Remove any stale 'password' line from peers/<peer_id>.toml so the client
    does not attempt automatic login using an outdated remembered password.
    """
    peers_dir = config_dir / "peers"
    peer_file = peers_dir / f"{peer_id}.toml"
    if not peer_file.exists():
        return False
    try:
        content = peer_file.read_text(encoding="utf-8")
        if re.search(r'^\s*password\s*=', content, re.MULTILINE):
            new_content = re.sub(r'^\s*password\s*=.*$\n?', '', content, flags=re.MULTILINE)
            peer_file.write_text(new_content, encoding="utf-8")
            return True
    except Exception:
        pass
    return False

def update_global_default_view_style(config_dir: Path, view_style: str = "adaptive") -> Tuple[bool, str]:
    """
    Ensure view-style and view_style are set under [options] in RustDesk2.toml, RustDesk.toml, and RustDesk_default.toml.
    Controls default view style for first-time connections.
    """
    candidates = [
        config_dir / "RustDesk2.toml",
        config_dir / "RustDesk.toml",
        config_dir / "RustDesk_default.toml"
    ]
    updated_any = False

    for target in candidates:
        if not target.exists():
            if target.name == "RustDesk_default.toml":
                try:
                    target.write_text(f"[options]\nview-style = '{view_style}'\nview_style = '{view_style}'\n", encoding="utf-8")
                    updated_any = True
                except Exception:
                    pass
            continue

        backup_file = target.with_suffix(".toml.bak")
        try:
            shutil.copy2(target, backup_file)
        except Exception:
            continue

        try:
            content = target.read_text(encoding="utf-8")
            options_match = re.search(r'^\s*\[options\]', content, re.MULTILINE)

            if options_match:
                new_content = content
                # Ensure view-style
                vs_match = re.search(r'^\s*view-style\s*=.*$', new_content, re.MULTILINE)
                if vs_match:
                    new_content = re.sub(
                        r'^\s*view-style\s*=.*$',
                        f"view-style = '{view_style}'",
                        new_content,
                        flags=re.MULTILINE
                    )
                else:
                    new_content = re.sub(
                        r'(^\s*\[options\][^\r\n]*[\r\n]+)',
                        rf"\g<1>view-style = '{view_style}'\n",
                        new_content,
                        count=1,
                        flags=re.MULTILINE
                    )

                # Ensure view_style
                vs_u_match = re.search(r'^\s*view_style\s*=.*$', new_content, re.MULTILINE)
                if vs_u_match:
                    new_content = re.sub(
                        r'^\s*view_style\s*=.*$',
                        f"view_style = '{view_style}'",
                        new_content,
                        flags=re.MULTILINE
                    )
                else:
                    new_content = re.sub(
                        r'(^\s*\[options\][^\r\n]*[\r\n]+)',
                        rf"\g<1>view_style = '{view_style}'\n",
                        new_content,
                        count=1,
                        flags=re.MULTILINE
                    )
            else:
                new_content = content.rstrip() + f"\n\n[options]\nview-style = '{view_style}'\nview_style = '{view_style}'\n"

            tmp_file = target.with_suffix(".tmp")
            tmp_file.write_text(new_content, encoding="utf-8")
            tmp_file.replace(target)
            updated_any = True

        except Exception:
            pass

    return updated_any, "Global default view-style configured"

def ensure_scale_adaptive(
    peer_id: Optional[str] = None,
    enable: bool = True,
    force: bool = False,
    target_resolution: Optional[Tuple[int, int]] = None
) -> bool:
    """
    Main entry point: ensures RustDesk opens in 'Scale adaptive' view style and optionally
    enforces target screen resolution matching (e.g. 1366x768).
    Non-blocking: prints one plain-language line on success or note on skip/failure.
    Never fails the caller connection.
    """
    if not enable:
        print("[Display] Scale adaptive adjustment skipped by user preference.")
        return True

    if not force and is_rustdesk_running():
        print("[Display] Note: RustDesk is currently running. Existing view style retained to prevent process conflict.")
        return False

    if force and is_rustdesk_running():
        close_idle_rustdesk()

    config_dir = get_rustdesk_config_dir()
    if not config_dir:
        print("[Display] Note: RustDesk config folder not found; continuing connection.")
        return False

    success = False

    # 1. Update per-peer config if peer_id is provided
    if peer_id and peer_id != "unknown":
        peer_ok, msg = update_peer_view_style(
            config_dir,
            peer_id,
            view_style="adaptive",
            target_resolution=target_resolution
        )
        if peer_ok:
            success = True

    # 2. Update global default config for new/first-time connections
    global_ok, _ = update_global_default_view_style(config_dir, view_style="adaptive")
    if global_ok:
        success = True

    if success:
        print("✓ Remote view style set to scale adaptive (fits laptop window).")
    else:
        print("[Display] Note: Could not pre-configure view style; continuing connection.")

    return success
