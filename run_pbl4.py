"""Khởi động PBL4 trên Windows (mặc định: ESP32-CAM + IoT Device API + cửa sổ log sạch)."""
import argparse
import os
from pathlib import Path
import subprocess
import webbrowser


ROOT = Path(__file__).resolve().parent
APP = ROOT / "DoAn_ChamCong_AI_Finetuned_Test"
if not APP.is_dir():
    APP = ROOT / "source" / "DoAn_ChamCong_AI_Finetuned_Test"

DEFAULT_ESP32_STREAM_URL = "http://esp32cam.local:81/stream"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Kiểm tra mà không mở cửa sổ")
    parser.add_argument(
        "--webcam",
        action="store_true",
        help="Dùng webcam máy tính thay cho ESP32-CAM",
    )
    parser.add_argument(
        "--esp32-url",
        default=os.getenv("ESP32_STREAM_URL", DEFAULT_ESP32_STREAM_URL),
        help="URL stream của ESP32-CAM (mặc định: %(default)s)",
    )
    parser.add_argument(
        "--iot",
        action="store_true",
        help="Giữ bật IoT Device API (:8082) ngay cả khi dùng --webcam",
    )
    args = parser.parse_args()
    powershell = (
        Path(os.getenv("SystemRoot", r"C:\Windows"))
        / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    command = [
        str(powershell), "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(APP / "scripts" / "start_test_clone.ps1"),
        "-ModelProfile", "finetuned",
    ]
    if args.webcam:
        command.extend(["-CameraSource", "webcam"])
        if args.iot:
            command.append("-EnableIoTDeviceApi")
    else:
        command.extend([
            "-CameraSource", "esp32",
            "-Esp32StreamUrl", args.esp32_url,
            "-EnableIoTDeviceApi",
        ])
    if not args.once:
        command.append("-NativePythonConsoles")
    result = subprocess.run(command, cwd=APP)
    if result.returncode == 0 and not args.once:
        webbrowser.open("http://127.0.0.1:8081/?action=login", new=2)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
