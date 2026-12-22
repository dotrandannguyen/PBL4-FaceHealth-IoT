"""Single-owner camera sources and a non-blocking latest-frame pump for AI1.

Frames are BGR ndarrays with a monotonic capture timestamp and a source sequence
number. Only this module opens VideoCapture; application routes consume the
shared FramePump instead of reading the device concurrently.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import socket
import sys
import threading
import time
from urllib.parse import urlsplit
import urllib.request

import cv2
import numpy as np


STALE_FRAME_SECONDS = 0.75
MAX_JPEG_BYTES = 5 * 1024 * 1024
DEFAULT_ESP32_STREAM_URL = "http://esp32cam.local:81/stream"


@dataclass(frozen=True)
class FramePacket:
    frame: np.ndarray
    sequence: int
    captured_at: float


class CameraSource:
    """Common interface for webcam and ESP32-CAM sources."""

    def get_frame(self) -> FramePacket | None:
        raise NotImplementedError

    def is_opened(self) -> bool:
        raise NotImplementedError

    def release(self) -> None:
        raise NotImplementedError


class WebcamSource(CameraSource):
    """Open one working Windows webcam, checking a real frame before selecting it."""

    def __init__(self, indexes=range(6), width=640, height=480, fps=30):
        self._capture = None
        self._lock = threading.Lock()
        self._sequence = 0
        self._first: FramePacket | None = None
        self._selected_index: int | None = None
        self._selected_backend: str | None = None
        self._open_failures: list[str] = []
        backends = ([cv2.CAP_MSMF, cv2.CAP_DSHOW, cv2.CAP_ANY]
                    if sys.platform == "win32" else [cv2.CAP_ANY])
        backend_names = {cv2.CAP_MSMF: "MSMF", cv2.CAP_DSHOW: "DSHOW", cv2.CAP_ANY: "AUTO"}
        for index in indexes:
            for backend in backends:
                capture = None
                label = f"index {int(index)} / {backend_names.get(backend, str(backend))}"
                try:
                    capture = cv2.VideoCapture(int(index), backend)
                    if not capture.isOpened():
                        self._open_failures.append(f"{label}: open failed")
                        capture.release()
                        continue
                    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                    capture.set(cv2.CAP_PROP_FPS, fps)
                    packet = None
                    for _ in range(3):
                        ok, frame = capture.read()
                        if ok and isinstance(frame, np.ndarray) and frame.size:
                            packet = FramePacket(frame.copy(), 1, time.monotonic())
                            break
                    if packet is None:
                        self._open_failures.append(f"{label}: opened but no frame")
                        capture.release()
                        continue
                    self._capture = capture
                    self._sequence = 1
                    self._first = packet
                    self._selected_index = int(index)
                    self._selected_backend = backend_names.get(backend, str(backend))
                    return
                except Exception as exception:
                    self._open_failures.append(f"{label}: {type(exception).__name__}: {exception}")
                    if capture is not None:
                        capture.release()

    def diagnostic(self) -> str:
        if self.is_opened():
            return f"Webcam đã mở tại index {self._selected_index} ({self._selected_backend})."
        details = "; ".join(self._open_failures[-6:])
        summary = "Không mở được webcam ở các index 0–5 hoặc không đọc được frame. Có thể camera đang bị ứng dụng khác sử dụng, Windows chưa cấp quyền, hoặc index camera khác."
        return f"{summary} Chi tiết thử camera: {details}" if details else summary

    def is_opened(self) -> bool:
        return self._capture is not None and self._capture.isOpened()

    def get_frame(self) -> FramePacket | None:
        with self._lock:
            if self._first is not None:
                packet, self._first = self._first, None
                return packet
            if not self.is_opened():
                return None
            ok, frame = self._capture.read()
            if not ok or not isinstance(frame, np.ndarray) or frame.size == 0:
                return None
            self._sequence += 1
            return FramePacket(frame.copy(), self._sequence, time.monotonic())

    def release(self) -> None:
        with self._lock:
            if self._capture is not None:
                self._capture.release()
                self._capture = None


def validate_stream_url(url: str) -> str:
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise ValueError("ESP32-CAM stream URL is invalid.")
    parsed = urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None):
        raise ValueError("ESP32-CAM stream URL must be HTTP(S) without embedded credentials.")
    return url


class Esp32MjpegSource(CameraSource):
    """Reconnectable MJPEG reader that exposes only recent, decoded JPEG frames."""

    _mdns_cache: dict[str, tuple[str, float]] = {}
    _mdns_cache_lock = threading.Lock()
    _MDNS_CACHE_TTL_SECONDS = 60.0

    def __init__(self, url=DEFAULT_ESP32_STREAM_URL, stale_seconds=STALE_FRAME_SECONDS,
                 startup_wait_seconds=3.5, warmup_frames=None):
        self.url = validate_stream_url(url)
        self.stale_seconds = float(stale_seconds)
        if warmup_frames is None:
            raw_warmup = os.getenv("AI1_ESP32_WARMUP_FRAMES", "4")
            try:
                warmup_frames = int(raw_warmup)
            except (TypeError, ValueError):
                warmup_frames = 4
        self._warmup_frames = max(0, int(warmup_frames))
        self._warmup_remaining = self._warmup_frames
        self._lock = threading.Lock()
        self._running = True
        self._sequence = 0
        self._latest: FramePacket | None = None
        self._first_frame_event = threading.Event()
        self._worker = threading.Thread(target=self._read_stream, daemon=True, name="ai1-esp32-mjpeg")
        self._worker.start()
        if startup_wait_seconds and startup_wait_seconds > 0:
            self._first_frame_event.wait(timeout=float(startup_wait_seconds))

    def is_opened(self) -> bool:
        return self._running

    def get_frame(self) -> FramePacket | None:
        with self._lock:
            packet = self._latest
            if packet is None or time.monotonic() - packet.captured_at > self.stale_seconds:
                return None
            return FramePacket(packet.frame.copy(), packet.sequence, packet.captured_at)

    def _connection_url(self) -> str:
        parsed = urlsplit(self.url)
        hostname = parsed.hostname or ""
        if hostname.endswith(".local"):
            now = time.monotonic()
            with self._mdns_cache_lock:
                cached = self._mdns_cache.get(hostname)
                if cached is not None and now - cached[1] < self._MDNS_CACHE_TTL_SECONDS:
                    return self.url.replace(hostname, cached[0], 1)
            try:
                address = socket.gethostbyname(hostname)
                with self._mdns_cache_lock:
                    self._mdns_cache[hostname] = (address, time.monotonic())
                return self.url.replace(hostname, address, 1)
            except OSError:
                return self.url
        return self.url

    def _invalidate_mdns_cache(self) -> None:
        hostname = urlsplit(self.url).hostname or ""
        if hostname.endswith(".local"):
            with self._mdns_cache_lock:
                self._mdns_cache.pop(hostname, None)

    def _decode_jpegs(self, buffer: bytearray) -> None:
        while self._running:
            start = buffer.find(b"\xff\xd8")
            if start < 0:
                if len(buffer) > MAX_JPEG_BYTES:
                    del buffer[:-1]
                return
            end = buffer.find(b"\xff\xd9", start + 2)
            if end < 0:
                if start:
                    del buffer[:start]
                if len(buffer) > MAX_JPEG_BYTES:
                    del buffer[:-1]
                return
            encoded = bytes(buffer[start:end + 2])
            del buffer[:end + 2]
            if len(encoded) > MAX_JPEG_BYTES:
                continue
            frame = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None or frame.ndim != 3 or frame.size == 0:
                continue
            warmup_left = getattr(self, "_warmup_remaining", 0)
            if warmup_left > 0:
                self._warmup_remaining = warmup_left - 1
                continue
            with self._lock:
                self._sequence += 1
                self._latest = FramePacket(frame, self._sequence, time.monotonic())
            first_event = getattr(self, "_first_frame_event", None)
            if first_event is not None:
                first_event.set()

    def _read_stream(self) -> None:
        while self._running:
            buffer = bytearray()
            if hasattr(self, "_warmup_frames"):
                self._warmup_remaining = int(self._warmup_frames)
            try:
                request = urllib.request.Request(self._connection_url(), headers={"User-Agent": "AI1-CameraSource"})
                with urllib.request.urlopen(request, timeout=3.0) as response:
                    while self._running:
                        chunk = response.read(4096)
                        if not chunk:
                            break
                        buffer.extend(chunk)
                        self._decode_jpegs(buffer)
            except Exception:
                self._invalidate_mdns_cache()
            if self._running:
                time.sleep(0.5)

    def release(self) -> None:
        self._running = False
        first_event = getattr(self, "_first_frame_event", None)
        if first_event is not None:
            first_event.set()
        worker = self._worker
        if worker.is_alive():
            worker.join(timeout=3.5)


class FramePump:
    """Read a source in the background and serve cloned, fresh latest snapshots."""

    def __init__(self, source: CameraSource, stale_seconds=STALE_FRAME_SECONDS):
        self.source = source
        self.stale_seconds = float(stale_seconds)
        self._lock = threading.Lock()
        self._running = True
        self._latest: FramePacket | None = None
        self._initial_sequence = -1
        try:
            initial = self.source.get_frame()
        except Exception:
            initial = None
        if (initial is not None and isinstance(initial.frame, np.ndarray)
                and initial.frame.ndim == 3 and initial.frame.shape[2] == 3 and initial.frame.size > 0):
            self._latest = FramePacket(initial.frame.copy(), initial.sequence, initial.captured_at)
            self._initial_sequence = initial.sequence
        self._worker = threading.Thread(target=self._pump, daemon=True, name="ai1-frame-pump")
        self._worker.start()

    def is_opened(self) -> bool:
        return self._running and self.source.is_opened()

    def _pump(self) -> None:
        last_sequence = self._initial_sequence
        while self._running:
            try:
                packet = self.source.get_frame()
            except Exception:
                packet = None
            if packet is None or packet.sequence == last_sequence:
                time.sleep(0.01)
                continue
            if (not isinstance(packet.frame, np.ndarray) or packet.frame.ndim != 3
                    or packet.frame.shape[2] != 3 or packet.frame.size == 0):
                time.sleep(0.01)
                continue
            last_sequence = packet.sequence
            with self._lock:
                self._latest = FramePacket(packet.frame.copy(), packet.sequence, packet.captured_at)

    def get_frame(self) -> FramePacket | None:
        with self._lock:
            packet = self._latest
            if packet is None or time.monotonic() - packet.captured_at > self.stale_seconds:
                return None
            return FramePacket(packet.frame.copy(), packet.sequence, packet.captured_at)

    def diagnostic(self) -> str:
        diagnostic = getattr(self.source, "diagnostic", None)
        if callable(diagnostic):
            return str(diagnostic())
        return "Nguồn camera chưa có thông tin chẩn đoán chi tiết."

    def release(self) -> None:
        self._running = False
        self.source.release()
        if self._worker.is_alive():
            self._worker.join(timeout=1.0)


def open_camera():
    source_type = os.getenv("AI1_CAMERA_SOURCE", "webcam").strip().lower()
    if source_type in {"esp32", "esp32cam", "mjpeg"}:
        esp32_stale = float(os.getenv("AI1_ESP32_STALE_SECONDS", "2.0"))
        source = Esp32MjpegSource(
            os.getenv("AI1_ESP32_STREAM_URL", DEFAULT_ESP32_STREAM_URL),
            stale_seconds=esp32_stale,
        )
        return FramePump(source, stale_seconds=esp32_stale)
    elif source_type == "webcam":
        source = WebcamSource()
    else:
        raise ValueError("AI1_CAMERA_SOURCE must be webcam or esp32.")
    return FramePump(source)
