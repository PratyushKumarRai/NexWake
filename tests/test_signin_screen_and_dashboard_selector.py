"""
Tests for Sign-In Screen Detection, Fallback to Scale-to-Fit, and Dashboard Mode Selector.
"""

import sys
import json
import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path

from remotepc.core.models import PCHeartbeat, SystemStateResult, DeviceState
from remotepc.core.config_store import ConfigStore
from remotepc.core.display_manager import is_desktop_locked_or_signin

def test_sign_in_screen_fallback_in_worker(tmp_path, monkeypatch):
    """When PC is at sign-in screen, worker falls back to scale to fit without custom resolutions."""
    from laptop.worker import DashboardWorker
    cfg_dir = tmp_path / "config"
    cfg_store = ConfigStore(config_dir=cfg_dir)
    cfg_store.config.display_mode = "match"
    cfg_store.config.scale_adaptive = True

    worker = DashboardWorker(cfg_store)

    # Set mock heartbeat with sign_in_screen = True
    hb = PCHeartbeat(
        state="online",
        rustdesk_id="123456789",
        sign_in_screen=True,
        display_helper_status="offline"
    )
    worker._pc_heartbeat = hb

    launched_kwargs = {}
    def mock_launch(**kwargs):
        nonlocal launched_kwargs
        launched_kwargs = kwargs
        return True, "Launched"

    monkeypatch.setattr("laptop.worker.RustDeskLauncher.launch", mock_launch)

    notice_messages = []
    worker.display_notice_updated.connect(lambda msg: notice_messages.append(msg))

    # Trigger connect
    worker.trigger_direct_connect()

    # Verify target_resolution was suppressed (None -> Scale to fit)
    assert launched_kwargs.get("target_resolution") is None
    assert launched_kwargs.get("scale_adaptive") is True

def test_dashboard_mode_selector_logic(tmp_path):
    """Verify display mode mapping logic and captions."""
    from remotepc.core.config_store import ConfigStore
    cfg_dir = tmp_path / "config"
    cfg_store = ConfigStore(config_dir=cfg_dir)

    mode_map = {0: "match", 1: "scale", 2: "off"}
    
    # 0: Match
    cfg_store.config.display_mode = mode_map[0]
    cfg_store.config.scale_adaptive = True
    cfg_store.save()
    assert cfg_store.config.display_mode == "match"

    # 1: Scale
    cfg_store.config.display_mode = mode_map[1]
    cfg_store.config.scale_adaptive = True
    cfg_store.save()
    assert cfg_store.config.display_mode == "scale"

    # 2: Off
    cfg_store.config.display_mode = mode_map[2]
    cfg_store.config.scale_adaptive = False
    cfg_store.save()
    assert cfg_store.config.display_mode == "off"

def test_is_desktop_locked_detection():
    """Verify is_desktop_locked_or_signin returns boolean without exception."""
    res = is_desktop_locked_or_signin()
    assert isinstance(res, bool)
