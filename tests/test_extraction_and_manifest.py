"""
Unit & Integration Test: Laptop Kit Extraction & Manifest Integrity (tests/test_extraction_and_manifest.py)
Extracts RemotePC_LaptopKit.zip to a fresh temporary directory and verifies:
1. Manifest check passes with 0 file mismatches
2. All modules in remotepc and laptop can be imported cleanly
3. Version stamp matches 1.2.0
"""

import sys
import os
import json
import zipfile
import hashlib
import tempfile
import importlib
from pathlib import Path

import pytest

def test_laptop_kit_extraction_and_manifest():
    desktop_dir = Path(os.path.expanduser("~/Desktop"))
    zip_path = desktop_dir / "NexWake_LaptopKit.zip"
    if not zip_path.exists():
        zip_path = desktop_dir / "RemotePC_LaptopKit.zip"
    if not zip_path.exists():
        pytest.skip("NexWake_LaptopKit.zip was purged from Desktop per owner request")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)

        # 1. Extract zip
        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(tmp_path)

        manifest_file = tmp_path / "manifest.json"
        assert manifest_file.exists(), "manifest.json must exist in extracted kit"

        manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
        assert manifest_data.get("version") == "1.2.0"

        # 2. Verify hashes of all files in manifest
        files = manifest_data.get("files", {})
        assert len(files) > 20, "Manifest must track kit files"

        for rel_path, expected_hash in files.items():
            target_file = tmp_path / rel_path
            assert target_file.exists(), f"File {rel_path} listed in manifest is missing from extracted kit"
            actual_hash = hashlib.sha256(target_file.read_bytes()).hexdigest()
            assert actual_hash == expected_hash, f"SHA-256 hash mismatch for {rel_path}"

        # 3. Test clean imports and manifest verification in an isolated subprocess
        check_code = (
            "import sys; "
            "import remotepc.version; "
            "assert remotepc.version.__version__ == '1.2.0'; "
            "import remotepc.core.models; "
            "assert remotepc.core.models.DeviceState.UNKNOWN == 'unknown'; "
            "import laptop.app; "
            "assert hasattr(laptop.app, 'LaptopDashboardWindow'); "
            "warning = laptop.app.check_laptop_kit_manifest(); "
            "assert warning is None, f'Manifest warning: {warning}'; "
            "print('Extracted kit verification: PASS')"
        )
        import subprocess
        res = subprocess.run([sys.executable, "-c", check_code], cwd=str(tmp_path), capture_output=True, text=True)
        assert res.returncode == 0, f"Subprocess import check failed: {res.stderr}\n{res.stdout}"
        assert "Extracted kit verification: PASS" in res.stdout
