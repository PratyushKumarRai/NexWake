#!/usr/bin/env python3
"""
Remote PC: RustDesk Client View Style & Display Configuration (laptop/rustdesk_config.py)
Configures client view styles (e.g. "Scale adaptive") to ensure remote sessions
automatically fit smaller laptop screens without manual clicking or altering remote resolution.

Re-exports from remotepc.core.view_style with backward compatibility.
"""

import os
import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

try:
    from remotepc.core.view_style import (
        get_rustdesk_config_dir,
        is_rustdesk_running,
        close_idle_rustdesk,
        update_peer_view_style,
        update_global_default_view_style,
        ensure_scale_adaptive,
        clear_peer_cached_password,
    )
except ImportError:
    # Standalone script execution fallback
    from view_style import (
        get_rustdesk_config_dir,
        is_rustdesk_running,
        close_idle_rustdesk,
        update_peer_view_style,
        update_global_default_view_style,
        ensure_scale_adaptive,
        clear_peer_cached_password,
    )

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="RustDesk View Style Configurator")
    parser.add_argument("--peer-id", help="Target RustDesk Peer ID")
    parser.add_argument("--style", default="adaptive", choices=["adaptive", "original", "stretch"])
    parser.add_argument("--force", action="store_true", help="Force configuration even if RustDesk is currently running")
    args = parser.parse_args()

    cfg_dir = get_rustdesk_config_dir()
    print(f"RustDesk Config Directory: {cfg_dir}")
    if args.peer_id:
        ok, msg = update_peer_view_style(cfg_dir, args.peer_id, args.style)
        print(f"Peer Result: {msg}")
    g_ok, g_msg = update_global_default_view_style(cfg_dir, args.style)
    print(f"Global Result: {g_msg}")
    res = ensure_scale_adaptive(args.peer_id, enable=True, force=args.force)
    print(f"Ensure Result: {res}")
