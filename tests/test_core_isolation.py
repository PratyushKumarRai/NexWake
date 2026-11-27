"""
Unit tests for remotepc core package isolation.
Verifies that remotepc.core is 100% self-contained and does NOT import from tools.
"""

import sys
from unittest.mock import patch

def test_remotepc_core_isolation():
    # Simulate an environment where tools is absent
    with patch.dict(sys.modules, {"tools": None}):
        import remotepc.core
        import remotepc.core.clipboard
        import remotepc.core.view_style
        import remotepc.core.rustdesk_launcher
        import remotepc.core.wake_controller
        import remotepc.core.display
        import laptop.app

        assert remotepc.core.clipboard.copy_hardened is not None
        assert remotepc.core.view_style.ensure_scale_adaptive is not None
        assert remotepc.core.rustdesk_launcher.RustDeskLauncher is not None
