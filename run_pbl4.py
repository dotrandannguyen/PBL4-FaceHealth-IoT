"""Khởi động PBL4 trên Windows (ESP32-CAM + IoT :8082 + Cloudflare Tunnel + cửa sổ log sạch)."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import time
import webbrowser


ROOT = Path(__file__).resolve().parent
APP = ROOT / "DoAn_ChamCong_AI_Finetuned_Test"
if not APP.is_dir():
    APP = ROOT / "source" / "DoAn_ChamCong_AI_Finetuned_Test"

DEFAULT_ESP32_STREAM_URL = "http://esp32cam.local:81/stream"
DEFAULT_PUBLIC_URL = "https://chamcong.bksmap-tvsv-dut.id.vn/?action=login"
DEFAULT_LOCAL_URL = "http://127.0.0.1:8081/?action=login"
DEFAULT_TUNNEL_NAME = "pbl4-chamcong"


def find_cloudflared() -> Path | None:
    found = shutil.which("cloudflared")
    if found:
        return Path(found)
    for candidate in (
        Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe"),
        Path(r"C:\Program Files\cloudflared\cloudflared.exe"),
    ):
        if candidate.is_file():
            return candidate
    return None


def is_cloudflared_running() -> bool:
    try:
        probe = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq cloudflared.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return "cloudflared.exe" in (probe.stdout or "").lower()
    except Exception:
        return False


def ensure_cloudflare_tunnel(tunnel_name: str = DEFAULT_TUNNEL_NAME) -> bool:
    exe = find_cloudflared()
    cfg = Path.home() / ".cloudflared" / "config.yml"
    if exe is None or not cfg.is_file():
        print("[TUNNEL] Chua tim thay cloudflared.exe hoac ~/.cloudflared/config.yml; bo qua tu bat Tunnel.")
        return False
    if is_cloudflared_running():
        print(f"[TUNNEL] Cloudflare Tunnel ({tunnel_name}) da dang chay.")
        return True
    log_dir = APP / "runtime" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "cloudflared-tunnel.log"
    creation_flags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    with open(log_path, "ab") as log_handle:
        subprocess.Popen(
            [str(exe), "tunnel", "--config", str(cfg), "run", tunnel_name],
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
            close_fds=True,
        )
    print(f"[TUNNEL] Da bat Cloudflare Tunnel ({tunnel_name}) chay nen (log: {log_path}).")
    time.sleep(2.5)
    return True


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
    parser.add_argument(
        "--local",
        action="store_true",
        help="Mở địa chỉ cục bộ http://127.0.0.1:8081 thay cho tên miền đã deploy",
    )
    parser.add_argument(
        "--url",
        default=os.getenv("PBL4_PUBLIC_URL", DEFAULT_PUBLIC_URL),
        help="URL trang web mở sau khi khởi động (mặc định: %(default)s)",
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
        if args.local:
            webbrowser.open(DEFAULT_LOCAL_URL, new=2)
        else:
            ensure_cloudflare_tunnel()
            webbrowser.open(args.url, new=2)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
