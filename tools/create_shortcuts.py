"""
Tools: Create Windows Shortcuts with Custom NexWake Icons (tools/create_shortcuts.py)
Creates .lnk shortcuts with embedded nexwake.ico icon for zero-confusion launching:
1. "NexWake Host.lnk" -> launch_nexwake_host.bat
2. "NexWake (Laptop).lnk" -> launch_nexwake.bat
"""

import sys
import subprocess
from pathlib import Path

WORKSPACE_DIR = Path(__file__).resolve().parent.parent

def create_shortcut(lnk_path: Path, target_path: Path, icon_path: Path, working_dir: Path, description: str = ""):
    ps_script = f"""
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut('{lnk_path.resolve()}')
$s.TargetPath = '{target_path.resolve()}'
$s.WorkingDirectory = '{working_dir.resolve()}'
$s.IconLocation = '{icon_path.resolve()},0'
$s.Description = '{description}'
$s.Save()
"""
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"✓ Created shortcut: {lnk_path.name} -> {target_path.name} (Icon: {icon_path.name})")
    else:
        print(f"✗ Failed to create shortcut {lnk_path.name}: {res.stderr}")

def main():
    icon_file = WORKSPACE_DIR / "assets" / "icons" / "nexwake.ico"
    if not icon_file.exists():
        print(f"Icon not found: {icon_file}")
        return

    # 1. Host Shortcut in workspace root
    create_shortcut(
        lnk_path=WORKSPACE_DIR / "NexWake Host.lnk",
        target_path=WORKSPACE_DIR / "launch_nexwake_host.bat",
        icon_path=icon_file,
        working_dir=WORKSPACE_DIR,
        description="NexWake Host - PC Setup, Wake-on-LAN & Remote Access"
    )

    # 2. Laptop Client Shortcut in workspace root
    create_shortcut(
        lnk_path=WORKSPACE_DIR / "NexWake (Laptop).lnk",
        target_path=WORKSPACE_DIR / "launch_nexwake.bat",
        icon_path=icon_file,
        working_dir=WORKSPACE_DIR,
        description="NexWake - Laptop Dashboard"
    )

    # 3. Also create in laptop folder for when kit is used
    laptop_dir = WORKSPACE_DIR / "laptop"
    if laptop_dir.exists():
        laptop_icon = laptop_dir / "assets" / "icons" / "nexwake.ico"
        if not laptop_icon.exists():
            laptop_icon = icon_file
        create_shortcut(
            lnk_path=laptop_dir / "NexWake.lnk",
            target_path=laptop_dir / "run_dashboard.bat",
            icon_path=laptop_icon,
            working_dir=laptop_dir,
            description="NexWake - Laptop Dashboard"
        )

if __name__ == "__main__":
    main()
