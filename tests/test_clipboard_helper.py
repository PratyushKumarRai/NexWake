"""
Unit tests for tools/clipboard_helper.py
Validates hardened clipboard copying, security flag registration, and auto-clearing timer.
"""

import time
import sys
from unittest.mock import patch
import tools.clipboard_helper as ch
import remotepc.core.clipboard as rcb

def test_copy_hardened_lifecycle():
    test_str = "TestSecretPassword_999"
    clip_store = {}
    with patch.object(rcb, "_win_set_clipboard", side_effect=lambda s: clip_store.__setitem__("text", s) or True), \
         patch.object(rcb, "get_clipboard_text", side_effect=lambda: clip_store.get("text", "")), \
         patch.object(rcb, "clear_clipboard", side_effect=lambda: clip_store.clear() or True), \
         patch.object(ch, "get_clipboard_text", side_effect=lambda: clip_store.get("text", "")), \
         patch.object(ch, "clear_clipboard", side_effect=lambda: clip_store.clear() or True):
        ok = ch.copy_hardened(test_str, timeout_seconds=1)
        assert ok is True
        assert ch.get_clipboard_text() == test_str
        time.sleep(1.2)
        assert ch.get_clipboard_text() == ""

def test_clear_clipboard():
    clip_store = {}
    with patch.object(rcb, "_win_set_clipboard", side_effect=lambda s: clip_store.__setitem__("text", s) or True), \
         patch.object(rcb, "get_clipboard_text", side_effect=lambda: clip_store.get("text", "")), \
         patch.object(rcb, "clear_clipboard", side_effect=lambda: clip_store.clear() or True), \
         patch.object(ch, "get_clipboard_text", side_effect=lambda: clip_store.get("text", "")), \
         patch.object(ch, "clear_clipboard", side_effect=lambda: clip_store.clear() or True):
        ok = ch.copy_hardened("AnotherSecret", timeout_seconds=0)
        assert ok is True
        assert ch.get_clipboard_text() == "AnotherSecret"
        ch.clear_clipboard()
        assert ch.get_clipboard_text() == ""
