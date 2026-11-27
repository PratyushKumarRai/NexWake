#!/usr/bin/env python3
"""
Remote PC: RustDesk Client View Style & Display Configuration (tools/rustdesk_config.py)
Re-exports from remotepc.core.view_style with backward compatibility for CLI and tests.
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from remotepc.core.view_style import (
    get_rustdesk_config_dir,
    is_rustdesk_running,
    update_peer_view_style,
    update_global_default_view_style,
    ensure_scale_adaptive as _core_ensure_scale_adaptive,
)

def ensure_scale_adaptive(peer_id=None, enable=True, force=False, target_resolution=None):
    if not enable:
        print("[Display] Scale adaptive adjustment skipped by user preference.")
        return True
    if not force and is_rustdesk_running():
        print("[Display] Note: RustDesk is currently running. Existing view style retained to prevent process conflict.")
        return False
    return _core_ensure_scale_adaptive(peer_id=peer_id, enable=enable, force=force, target_resolution=target_resolution)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="RustDesk View Style Configurator")
    parser.add_argument("--peer-id", help="Target RustDesk Peer ID")
    parser.add_argument("--style", default="adaptive", choices=["adaptive", "original", "stretch"])
    args = parser.parse_args()

    cfg_dir = get_rustdesk_config_dir()
    print(f"RustDesk Config Directory: {cfg_dir}")
    if args.peer_id:
        ok, msg = update_peer_view_style(cfg_dir, args.peer_id, args.style)
        print(f"Peer Result: {msg}")
    g_ok, g_msg = update_global_default_view_style(cfg_dir, args.style)
    print(f"Global Result: {g_msg}")
