"""Mở PBL4 bằng Python và hiện log thật trong terminal."""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
APP = ROOT / "DoAn_ChamCong_AI_Finetuned_Test"
LOGS = APP / "runtime" / "logs"
LOGIN = "http://127.0.0.1:8081/?action=login"
LABELS = {"LAUNCHER": "KHỞI ĐỘNG", "AI1": "AI", "CAMERA": "CAMERA",
          "DATABASE": "MYSQL", "WEB": "WEB", "KIOSK": "CHẤM CÔNG"}


def say(source, message, stamp=None):
    print(f"{stamp or time.strftime('%H:%M:%S')}  {source}  {message}", flush=True)


STREAMS = {
    "web-": "PHP", "ai1-": "AI", "camera-": "Camera",
    "mysql-": "MySQL", "iot-api-": "IoT",
}


def console_files():
    # Read the most recent captured stdout/stderr per service, not old runs.
    for prefix, source in STREAMS.items():
        for stream in ("stdout", "stderr"):
            paths = list(LOGS.glob(f"{prefix}*.{stream}.log"))
            if paths:
                yield max(paths, key=lambda path: path.name), source, stream
    for filename, source in (("ai1-technical.log", "AI"), ("camera-technical.log", "Camera")):
        path = LOGS / filename
        if path.is_file():
            yield path, source, "logging"


def mask_credentials(line):
    return re.sub(r"(?i)(authorization|password|passwd|token|secret|api[_-]?key)(\s*[:=]\s*)(?:Bearer\s+)?[^\s&]+",
                  r"\1\2[redacted]", line)


def print_native(row, source, stream):
    try:
        text = row.decode("utf-8-sig").rstrip("\r\n")
    except UnicodeDecodeError:
        text = row.decode("mbcs" if os.name == "nt" else "utf-8", errors="replace").rstrip("\r\n")
    print(f"[{source} {stream}] {mask_credentials(text)}", flush=True)


def display_console(offsets, recent=False):
    for path, source, stream in console_files():
        try:
            with path.open("rb") as handle:
                end = handle.seek(0, os.SEEK_END)
                if path not in offsets and recent:
                    print_tail(handle, end, source, stream)
                    offsets[path] = end
                    continue
                offset = offsets.setdefault(path, 0)
                handle.seek(offset if offset <= end else 0)
                while raw := handle.readline():
                    if not raw.endswith(b"\n"):
                        break
                    print_native(raw, source, stream)
                    offsets[path] = handle.tell()
        except OSError:
            continue


def print_tail(handle, end, source, stream):
    head = max(0, end - 16_384)
    handle.seek(head)
    if head:
        handle.readline()
    for row in deque(handle, maxlen=3):
        print_native(row, source, stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Kiểm tra rồi thoát")
    args = parser.parse_args()
    launcher = APP / "scripts" / "start_test_clone.ps1"
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if not launcher.is_file() or not powershell.is_file():
        say("PBL4", "Không tìm thấy bộ khởi động của dự án.")
        return 1
    offsets = {}
    say("PBL4", "Đang kiểm tra web, MySQL, camera và AI…")
    try:
        startup = subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(launcher), "-ModelProfile", "finetuned", "-CameraSource", "webcam"],
            cwd=APP, capture_output=True, timeout=240)
        output = (startup.stdout + b"\n" + startup.stderr).decode("utf-8", errors="replace")
        # Preserve the launcher's normal stdout/stderr too.
        for row in startup.stdout.splitlines():
            print_native(row, "Khởi động", "stdout")
        for row in startup.stderr.splitlines():
            print_native(row, "Khởi động", "stderr")
        already = "CLONE_ALREADY_RUNNING " in output
        if startup.returncode or not (already or "CLONE_READY " in output):
            port = re.search(r"Port (\d+) is occupied", output)
            detail = f"Cổng {port.group(1)} đang được dùng. Không tắt dịch vụ đang chạy." if port else "Chưa khởi động được. Kiểm tra XAMPP và cấu hình PBL4."
            if "CLONE_START_ALREADY_IN_PROGRESS" in output:
                detail = "PBL4 đang được mở ở chỗ khác. Đợi một chút rồi chạy lại lệnh."
            say("PBL4", detail)
            return 1
        with urlopen("http://127.0.0.1:5101/health", timeout=4) as response:
            ai = json.load(response)
        if not ai.get("model_ready") or ai.get("operating_mode") != "PREVIEW_ONLY" or ai.get("attendance_ready") is not False:
            say("AI", "Chưa xác minh được chế độ xem thử.")
            return 1
        say("PBL4", "Đang chạy sẵn; không mở trùng." if already else "Đã khởi động.")
        say("AI", "Ngưỡng nhận diện " + str(ai["threshold"]).replace(".", ",") + "; không tự ghi công.")
        say("WEB", LOGIN)
        if already:
            print("Log gần nhất của các dịch vụ đang chạy:", flush=True)
        display_console(offsets, recent=already)
        if args.once:
            return 0
        webbrowser.open(LOGIN, new=2)
        print("Đang chờ log mới. Ctrl+C chỉ dừng xem log.", flush=True)
        while True:
            display_console(offsets)
            time.sleep(0.8)
    except KeyboardInterrupt:
        print("\nĐã dừng xem log.", flush=True)
        return 0
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        say("PBL4", "Không xác minh được trạng thái. Kiểm tra các dịch vụ tại máy này.")
        return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
