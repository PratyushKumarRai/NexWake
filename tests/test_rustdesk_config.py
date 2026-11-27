"""
Unit tests for tools/rustdesk_config.py
Validates safe editing of RustDesk view styles (Scale adaptive):
- File absent
- Key missing
- Key present with another value (e.g. 'original')
- Key already set
- Corrupt/unwritable file handling
- Running process guard
- Disabled user flag
"""

import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from tools.rustdesk_config import (
    get_rustdesk_config_dir,
    is_rustdesk_running,
    update_peer_view_style,
    update_global_default_view_style,
    ensure_scale_adaptive
)

def test_peer_config_file_absent(tmp_path):
    """When peers/<peer_id>.toml does not exist, it should be created with view_style = 'adaptive'."""
    peer_id = "123456789"
    ok, msg = update_peer_view_style(tmp_path, peer_id, "adaptive")

    assert ok is True
    peer_file = tmp_path / "peers" / f"{peer_id}.toml"
    assert peer_file.exists()
    content = peer_file.read_text(encoding="utf-8")
    assert "view_style = 'adaptive'" in content

def test_peer_config_key_missing(tmp_path):
    """When peer config exists but lacks view_style, add it while preserving other keys."""
    peer_id = "123456789"
    peers_dir = tmp_path / "peers"
    peers_dir.mkdir(parents=True)
    peer_file = peers_dir / f"{peer_id}.toml"
    peer_file.write_text("image_quality = 'balanced'\nshow_remote_cursor = true\n", encoding="utf-8")

    ok, msg = update_peer_view_style(tmp_path, peer_id, "adaptive")

    assert ok is True
    content = peer_file.read_text(encoding="utf-8")
    assert "view_style = 'adaptive'" in content
    assert "image_quality = 'balanced'" in content
    assert "show_remote_cursor = true" in content

    # Backup should exist
    bak_file = peers_dir / f"{peer_id}.toml.bak"
    assert bak_file.exists()
    assert "image_quality = 'balanced'" in bak_file.read_text(encoding="utf-8")

def test_peer_config_key_present_different_value(tmp_path):
    """When view_style is set to 'original', update it to 'adaptive' without touching other keys."""
    peer_id = "123456789"
    peers_dir = tmp_path / "peers"
    peers_dir.mkdir(parents=True)
    peer_file = peers_dir / f"{peer_id}.toml"
    peer_file.write_text("view_style = 'original'\nsize = [1920, 1080]\n", encoding="utf-8")

    ok, msg = update_peer_view_style(tmp_path, peer_id, "adaptive")

    assert ok is True
    content = peer_file.read_text(encoding="utf-8")
    assert "view_style = 'adaptive'" in content
    assert "original" not in content
    assert "size = [1920, 1080]" in content

def test_peer_config_key_already_adaptive(tmp_path):
    """When view_style is already 'adaptive', no unnecessary file overwrite occurs."""
    peer_id = "123456789"
    peers_dir = tmp_path / "peers"
    peers_dir.mkdir(parents=True)
    peer_file = peers_dir / f"{peer_id}.toml"
    peer_file.write_text("view_style = 'adaptive'\n", encoding="utf-8")

    ok, msg = update_peer_view_style(tmp_path, peer_id, "adaptive")
    assert ok is True
    assert "already 'adaptive'" in msg

def test_global_config_update(tmp_path):
    """RustDesk2.toml with [options] should have view-style = 'adaptive' added under [options]."""
    cfg_file = tmp_path / "RustDesk2.toml"
    cfg_file.write_text("rendezvous_server = 'test.com'\n\n[options]\nverification-method = 'use-permanent-password'\n", encoding="utf-8")

    ok, msg = update_global_default_view_style(tmp_path, "adaptive")
    assert ok is True

    content = cfg_file.read_text(encoding="utf-8")
    assert "[options]" in content
    assert "view-style = 'adaptive'" in content
    assert "verification-method = 'use-permanent-password'" in content

def test_corrupt_target_handling(tmp_path):
    """If target cannot be written, error is handled safely without crashing."""
    # Point to an impossible directory structure (file as directory)
    blocker = tmp_path / "peers"
    blocker.write_text("i am a file not a directory")

    ok, msg = update_peer_view_style(tmp_path, "123456789", "adaptive")
    assert ok is False
    assert "Could not" in msg

def test_ensure_scale_adaptive_disabled():
    """When enable=False, should immediately return True without modifying configs."""
    result = ensure_scale_adaptive("123456789", enable=False)
    assert result is True

def test_ensure_scale_adaptive_running_guard():
    """When RustDesk is already running, skip editing to avoid process file lock conflict."""
    with patch("tools.rustdesk_config.is_rustdesk_running", return_value=True):
        result = ensure_scale_adaptive("123456789", enable=True)
        assert result is False
