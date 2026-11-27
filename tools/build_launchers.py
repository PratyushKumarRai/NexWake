"""
Build Native Windows Launchers with Embedded NexWake Logo (tools/build_launchers.py)

Uses Windows built-in C# compiler (csc.exe) to create zero-dependency native PE executables:
1. NexWake_Host.exe (with nexwake.ico embedded) -> launches Host app
2. NexWake.exe (with nexwake.ico embedded) -> launches Laptop app
3. Creates Windows desktop and folder shortcuts (.lnk) with the NexWake logo.
"""

import sys
import subprocess
from pathlib import Path

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
CSC_PATH = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
if not CSC_PATH.exists():
    CSC_PATH = Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe")

HOST_CS_CODE = r"""
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class Program {
    [STAThread]
    static void Main(string[] args) {
        try {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string batFile = Path.Combine(baseDir, "launch_nexwake_host.bat");
            if (!File.Exists(batFile)) {
                MessageBox.Show("Could not find launch_nexwake_host.bat in:\n" + baseDir, "NexWake Host", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = "cmd.exe";
            string argStr = string.Join(" ", args);
            psi.Arguments = "/c \"" + batFile + "\" " + argStr;
            psi.WorkingDirectory = baseDir;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            psi.CreateNoWindow = true;
            psi.UseShellExecute = false;

            Process.Start(psi);
        } catch (Exception ex) {
            MessageBox.Show("Failed to launch NexWake Host:\n" + ex.Message, "NexWake Host", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
"""

LAPTOP_CS_CODE = r"""
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class Program {
    [STAThread]
    static void Main(string[] args) {
        try {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string batFile = Path.Combine(baseDir, "launch_nexwake.bat");
            if (!File.Exists(batFile)) {
                // Check laptop subdirectory
                string altBat = Path.Combine(baseDir, "laptop", "run_dashboard.bat");
                if (File.Exists(altBat)) {
                    batFile = altBat;
                } else {
                    MessageBox.Show("Could not find launch_nexwake.bat in:\n" + baseDir, "NexWake", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    return;
                }
            }

            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = "cmd.exe";
            string argStr = string.Join(" ", args);
            psi.Arguments = "/c \"" + batFile + "\" " + argStr;
            psi.WorkingDirectory = baseDir;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            psi.CreateNoWindow = true;
            psi.UseShellExecute = false;

            Process.Start(psi);
        } catch (Exception ex) {
            MessageBox.Show("Failed to launch NexWake:\n" + ex.Message, "NexWake", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
"""

def compile_launcher(cs_code: str, output_exe: Path, icon_path: Path):
    if not CSC_PATH.exists():
        print(f"Warning: csc.exe not found at {CSC_PATH}")
        return False

    temp_cs = WORKSPACE_DIR / "temp_launcher.cs"
    temp_cs.write_text(cs_code, encoding="utf-8")

    cmd = [
        str(CSC_PATH),
        "/nologo",
        "/target:winexe",
        f"/win32icon:{icon_path.resolve()}",
        f"/out:{output_exe.resolve()}",
        "/reference:System.Windows.Forms.dll",
        str(temp_cs.resolve())
    ]

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f"✓ Compiled native executable with logo icon: {output_exe.name}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ Compilation failed for {output_exe.name}:\n{e.stderr}")
        return False
    finally:
        if temp_cs.exists():
            temp_cs.unlink()

def main():
    icon_file = WORKSPACE_DIR / "assets" / "icons" / "nexwake.ico"
    if not icon_file.exists():
        print(f"Error: Icon file {icon_file} does not exist.")
        return

    # 1. Compile NexWake_Host.exe
    compile_launcher(HOST_CS_CODE, WORKSPACE_DIR / "NexWake_Host.exe", icon_file)

    # 2. Compile NexWake.exe
    compile_launcher(LAPTOP_CS_CODE, WORKSPACE_DIR / "NexWake.exe", icon_file)

    # Also build in laptop folder for laptop kit
    laptop_dir = WORKSPACE_DIR / "laptop"
    if laptop_dir.exists():
        compile_launcher(LAPTOP_CS_CODE, laptop_dir / "NexWake.exe", icon_file)

    # 3. Create Windows Shortcuts (.lnk) as well
    if str(WORKSPACE_DIR) not in sys.path:
        sys.path.insert(0, str(WORKSPACE_DIR))
    from tools.create_shortcuts import main as create_shortcuts_main
    create_shortcuts_main()

if __name__ == "__main__":
    main()
