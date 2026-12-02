from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import camera_relay
from camera_source import FramePacket


class StubSource:
    def __init__(self, packet=None, detail="fixture camera unavailable"):
        self.packet = packet
        self.detail = detail

    def is_opened(self):
        return self.packet is not None

    def get_frame(self):
        return self.packet

    def diagnostic(self):
        return self.detail

    def release(self):
        return None


def test_relay_returns_real_jpeg_and_frame_sequence(monkeypatch):
    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    source = StubSource(FramePacket(frame, 7, 123.0))
    monkeypatch.setattr(camera_relay, "_camera_source", lambda: source)
    monkeypatch.setattr(camera_relay, "_last_error", None)

    response = camera_relay.app.test_client().get("/internal/camera/frame")

    assert response.status_code == 200
    assert response.mimetype == "image/jpeg"
    assert response.data.startswith(b"\xff\xd8") and response.data.endswith(b"\xff\xd9")
    assert response.headers["X-Frame-Sequence"] == "7"


def test_relay_exposes_camera_failure_diagnostic(monkeypatch):
    source = StubSource(None, "Webcam index 0: open failed; có thể ứng dụng khác đang dùng webcam.")
    monkeypatch.setattr(camera_relay, "_camera_source", lambda: source)
    monkeypatch.setattr(camera_relay, "_last_error", None)

    response = camera_relay.app.test_client().get("/internal/camera/frame")
    payload = response.get_json()

    assert response.status_code == 503
    assert payload["code"] == "CAMERA_FRAME_UNAVAILABLE"
    assert "index 0" in payload["message"]
    assert "ứng dụng khác" in payload["message"]