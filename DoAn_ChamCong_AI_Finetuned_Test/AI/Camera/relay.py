"""Loopback camera relay for the clone; lazily opens one shared camera source."""
from __future__ import annotations

import atexit
import logging
import os
import threading
import time

import cv2
from flask import Flask, Response, jsonify, request
from camera_source import open_camera
from AI.pbl4_logging import configure_service_logging, log_event

app = Flask(__name__)
_source = None
_lock = threading.Lock()
_last_retry = 0.0
_last_frame_request = 0.0
_last_error: str | None = None
_last_logged_state = 'idle'
_IDLE_RELEASE_SECONDS = float(os.getenv('CAMERA_IDLE_RELEASE_SECONDS', '6.0'))


def _idle_reaper():
    global _source, _last_logged_state
    while True:
        time.sleep(2.0)
        with _lock:
            if (_source is not None
                    and _last_frame_request > 0.0
                    and time.monotonic() - _last_frame_request > _IDLE_RELEASE_SECONDS):
                try:
                    _source.release()
                except Exception:
                    pass
                _source = None
                _last_logged_state = 'idle'
                log_event("CAMERA", "INFO", "Camera chuyển về chế độ nghỉ do không có yêu cầu hình.")


threading.Thread(target=_idle_reaper, daemon=True, name='camera-relay-idle-reaper').start()


def _camera_source():
    global _source, _last_retry, _last_error, _last_logged_state
    with _lock:
        if _source is not None and not _source.is_opened() and time.monotonic() < _last_retry:
            return _source
        if _source is None or not _source.is_opened():
            if _source is not None:
                _source.release()
            try:
                _source = open_camera()
                _last_retry = time.monotonic() + 5.0
                _last_error = None
                if _last_logged_state != 'ready':
                    log_event("CAMERA", "INFO", "Camera đã kết nối và có thể cấp hình.")
                _last_logged_state = 'ready'
            except Exception as exception:
                _source = None
                _last_retry = time.monotonic() + 5.0
                _last_error = f"Không khởi tạo được camera source: {type(exception).__name__}: {exception}"
                logging.getLogger("camera.source").exception("Camera source initialization failed.")
                if _last_logged_state != 'unavailable':
                    log_event("CAMERA", "ERROR", "Không mở được camera; kiểm tra thiết bị hoặc quyền truy cập.", event_key="camera-open-failed", cooldown_seconds=15)
                _last_logged_state = 'unavailable'
        return _source


@app.get('/health')
def health():
    opened = bool(_source and _source.is_opened())
    camera_info = None
    if _source and callable(getattr(_source, 'diagnostic', None)):
        camera_info = str(_source.diagnostic())
    diagnostic = None if opened else (_last_error or camera_info or 'Relay đang chờ yêu cầu preview để mở camera.')
    return jsonify({
        'service': 'clone-camera-relay',
        'camera_opened': opened,
        'state': 'ready' if opened else ('unavailable' if _last_error else 'idle'),
        'diagnostic': diagnostic,
        'camera_info': camera_info,
    })


@app.get('/internal/camera/frame')
def frame():
    global _last_error, _last_logged_state, _last_frame_request
    if request.remote_addr not in {'127.0.0.1', '::1'}:
        return jsonify({'success': False, 'message': 'Local requests only.'}), 403
    _last_frame_request = time.monotonic()
    source = _camera_source()
    if source is None:
        detail = _last_error or 'Không khởi tạo được camera relay.'
        return jsonify({'success': False, 'code': 'CAMERA_START_FAILED', 'message': detail}), 503
    packet = source.get_frame()
    if packet is None:
        detail = str(source.diagnostic()) if callable(getattr(source, 'diagnostic', None)) else 'Không có frame mới từ nguồn camera.'
        _last_error = detail
        if _last_logged_state != 'unavailable':
            log_event("CAMERA", "WARN", "Nguồn camera chưa cấp được hình mới.", event_key="camera-frame-unavailable", cooldown_seconds=15)
        _last_logged_state = 'unavailable'
        return jsonify({'success': False, 'code': 'CAMERA_FRAME_UNAVAILABLE', 'message': detail}), 503
    encoded, image = cv2.imencode('.jpg', packet.frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    if not encoded:
        _last_error = 'Có frame nhưng không thể mã hóa JPEG.'
        return jsonify({'success': False, 'code': 'CAMERA_JPEG_ENCODE_FAILED', 'message': _last_error}), 503
    _last_error = None
    if _last_logged_state == 'unavailable':
        log_event("CAMERA", "INFO", "Nguồn camera đã hoạt động trở lại.")
    _last_logged_state = 'ready'
    return Response(
        image.tobytes(),
        mimetype='image/jpeg',
        headers={
            'Cache-Control': 'no-store',
            'X-Frame-Sequence': str(packet.sequence),
            'X-Frame-Monotonic': format(packet.captured_at, '.9f'),
        },
    )


@atexit.register
def _close_camera():
    if _source is not None:
        _source.release()


def main():
    import os
    configure_service_logging("CAMERA")
    log_event("CAMERA", "INFO", "Camera Relay đã khởi động; camera chỉ mở khi có yêu cầu hình.")
    app.run(host='127.0.0.1', port=int(os.getenv('CAMERA_SERVICE_PORT', '5100')), debug=False, use_reloader=False)


if __name__ == '__main__':
    main()