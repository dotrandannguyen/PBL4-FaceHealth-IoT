from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    _ZONE = ZoneInfo('Asia/Ho_Chi_Minh')
except ZoneInfoNotFoundError:  # Windows may not ship the IANA timezone database.
    _ZONE = timezone(timedelta(hours=7), name='Asia/Ho_Chi_Minh')
_EVENT_LOCK = threading.Lock()
_CONFIGURED: set[str] = set()
_LAST_EVENT: dict[str, float] = {}
_MAX_EVENT_BYTES = 2 * 1024 * 1024


def _root_dir() -> Path:
    configured = os.getenv("PBL4_ROOT")
    return Path(configured).resolve() if configured else Path(__file__).resolve().parent.parent


def _logs_dir() -> Path:
    directory = _root_dir() / "runtime" / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _safe_message(value: str) -> str:
    message = re.sub(r"[\r\n\t]+", " ", str(value)).strip()
    message = re.sub(r"(?i)\b(password|token|secret|authorization)\b\s*[:=]\s*\S+", r"\1=[redacted]", message)
    message = re.sub(r"(?i)\bMaNV\b\s*[:=]\s*\S+", "MaNV=[redacted]", message)
    message = re.sub(r"\bNV\d{2,}\b", "[employee]", message, flags=re.IGNORECASE)
    message = re.sub(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[email]", message, flags=re.IGNORECASE)
    message = re.sub(r"\b0\d{9,10}\b", "[phone]", message)
    return message[:240]


def configure_service_logging(service: str) -> None:
    name = service.upper()
    if name in _CONFIGURED:
        return
    logs = _logs_dir()
    technical = RotatingFileHandler(
        logs / f"{name.lower()}-technical.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    technical.setLevel(logging.DEBUG)
    technical.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    root = logging.getLogger()
    for handler in tuple(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass
    root.setLevel(logging.DEBUG)
    root.addHandler(technical)
    logging.captureWarnings(True)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    logging.getLogger("werkzeug.serving").setLevel(logging.WARNING)
    _CONFIGURED.add(name)


def _rotate_events(path: Path) -> None:
    try:
        if path.stat().st_size < _MAX_EVENT_BYTES:
            return
    except FileNotFoundError:
        return
    for index in range(4, 0, -1):
        source = path if index == 1 else Path(f"{path}.{index - 1}")
        target = Path(f"{path}.{index}")
        if source.exists():
            if target.exists():
                target.unlink()
            source.replace(target)


def log_event(
    service: str,
    level: str,
    message: str,
    *,
    event_key: str | None = None,
    cooldown_seconds: float = 0.0,
) -> None:
    name = service.upper()
    severity = level.upper()
    if severity not in {"INFO", "WARN", "ERROR"}:
        severity = "INFO"
    safe = _safe_message(message)
    now = time.monotonic()
    dedupe = f"{name}:{event_key}" if event_key else None
    with _EVENT_LOCK:
        if dedupe and now - _LAST_EVENT.get(dedupe, float("-inf")) < cooldown_seconds:
            return
        if dedupe:
            _LAST_EVENT[dedupe] = now
        stamp = datetime.now(_ZONE).isoformat(timespec="milliseconds")
        entry = {"timestamp": stamp, "service": name, "level": severity, "message": safe}
        path = _logs_dir() / f"{name.lower()}-events.jsonl"
        _rotate_events(path)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
        try:
            sys.stdout.write(f"{stamp} | {name} | {severity} | {safe}\n")
            sys.stdout.flush()
        except (OSError, UnicodeError):
            pass