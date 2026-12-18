"""Khởi động PBL4 trên Windows."""
import argparse
import os
from pathlib import Path
import subprocess
import webbrowser


ROOT = Path(__file__).resolve().parent
APP = ROOT / "DoAn_ChamCong_AI_Finetuned_Test"
if not APP.is_dir():
    APP = ROOT / "source" / "DoAn_ChamCong_AI_Finetuned_Test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Kiểm tra mà không mở cửa sổ")
    args = parser.parse_args()
    powershell = (
        Path(os.getenv("SystemRoot", r"C:\Windows"))
        / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    command = [
        str(powershell), "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(APP / "scripts" / "start_test_clone.ps1"),
        "-ModelProfile", "finetuned", "-CameraSource", "webcam",
    ]
    if not args.once:
        command.append("-NativePythonConsoles")
    result = subprocess.run(command, cwd=APP)
    if result.returncode == 0 and not args.once:
        webbrowser.open("http://127.0.0.1:8081/?action=login", new=2)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
