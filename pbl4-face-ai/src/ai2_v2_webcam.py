"""Local browser-based live webcam tester for AI2 v2 (MJPEG stream + 3-snapshot test)."""

from __future__ import annotations

import argparse
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import time

import cv2

from .ai2_v2_features import AI2V2Extractor, DEFAULT_ONNX_PATH, V2_RUN_DIR
from .ai2_v2_infer import load_v2_bundle, predict_triplet_v2

DEFAULT_ONNX_CONFIG = V2_RUN_DIR / "config_v2_onnx.json"

HTML_PAGE = """<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<title>AI2 v2 Webcam Test</title>
<style>
  body { margin: 0; background: #0f1419; color: #e6edf3; font-family: Segoe UI, sans-serif; display: flex; flex-direction: column; align-items: center; padding: 18px; }
  h2 { margin: 0 0 10px; font-size: 20px; }
  .meta { color: #9fb0c0; font-size: 13px; margin-bottom: 12px; }
  .cam { border: 2px solid #263241; border-radius: 10px; overflow: hidden; background: #000; width: 640px; max-width: 96vw; }
  .cam img { display: block; width: 100%; height: auto; transform: scaleX(-1); }
  .controls { display: flex; gap: 10px; margin: 14px 0; }
  button { border: 0; border-radius: 8px; padding: 10px 18px; font-size: 15px; font-weight: 600; cursor: pointer; color: #fff; }
  #btnTest { background: #2563eb; }
  #btnTest:disabled { opacity: 0.55; cursor: wait; }
  #btnQuit { background: #475569; }
  .card { width: 640px; max-width: 96vw; background: #171e26; border: 1px solid #263241; border-radius: 10px; padding: 14px 16px; box-sizing: border-box; }
  .label { font-size: 24px; font-weight: 700; margin-bottom: 6px; }
  .Normal { color: #38d46a; }
  .Fatigue { color: #ff5252; }
  .Unknown { color: #f5c542; }
  .thumbs { display: none; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 10px 0; }
  .thumb { background: #0f1419; border: 1px solid #263241; border-radius: 6px; padding: 4px; text-align: center; font-size: 12px; color: #9fb0c0; }
  .thumb img { width: 100%; border-radius: 4px; transform: scaleX(-1); display: block; margin-bottom: 4px; }
  .detail { font-family: Consolas, monospace; font-size: 13px; color: #cbd5e1; white-space: pre-wrap; }
</style>
</head>
<body>
  <h2>AI2 v2 — Kiểm thử Webcam trực tiếp (3 ảnh / ~0,5s)</h2>
  <div class="meta" id="meta">Đang tải...</div>
  <div class="cam"><img src="/stream" alt="Webcam Live"></div>
  <div class="controls">
    <button id="btnTest" onclick="runTest()">Test 3 ảnh (SPACE)</button>
    <button id="btnQuit" onclick="quitApp()">Tắt &amp; nhả cam</button>
  </div>
  <div class="card">
    <div class="label" id="resLabel">SẴN SÀNG</div>
    <div class="thumbs" id="thumbs"></div>
    <div class="detail" id="resDetail">Nhìn vào camera và nhấn SPACE hoặc nút "Test 3 ảnh"</div>
  </div>
<script>
const btn = document.getElementById('btnTest');
const lbl = document.getElementById('resLabel');
const det = document.getElementById('resDetail');
const thumbs = document.getElementById('thumbs');
fetch('/status').then(r => r.json()).then(d => {
  document.getElementById('meta').textContent = `Policy: ${d.policy} | Ngưỡng: ${d.threshold} | Độ nét tối thiểu: ${d.min_sharpness}`;
});
async function runTest() {
  if (btn.disabled) return;
  btn.disabled = true;
  lbl.className = 'label';
  lbl.textContent = 'ĐANG CHỤP 3 ẢNH...';
  det.textContent = 'Giữ trạng thái trong ~0,5 giây...';
  try {
    const r = await fetch('/test', { method: 'POST' });
    const d = await r.json();
    const previews = d.snapshots || [];
    delete d.snapshots;
    lbl.className = 'label ' + (d.label || 'Unknown');
    const scoreTxt = (typeof d.fatigue_score === 'number') ? `score=${d.fatigue_score.toFixed(3)}` : `reason=${d.reason}`;
    lbl.textContent = `${(d.label || 'Unknown').toUpperCase()}  |  ${scoreTxt}  |  ${d.latency_ms} ms`;
    if (previews.length === 3) {
      thumbs.style.display = 'grid';
      thumbs.innerHTML = previews.map((b64, i) => {
        const sc = (d.frame_scores && typeof d.frame_scores[i] === 'number') ? d.frame_scores[i].toFixed(3) : '—';
        return `<div class="thumb"><img src="data:image/jpeg;base64,${b64}">Ảnh ${i+1} (${(i*0.25).toFixed(2)}s): <b>${sc}</b></div>`;
      }).join('');
    }
    det.textContent = JSON.stringify(d, null, 2);
  } catch (e) {
    lbl.className = 'label Unknown';
    lbl.textContent = 'LỖI KẾT NỐI';
    det.textContent = String(e);
  } finally {
    btn.disabled = false;
  }
}
async function quitApp() {
  await fetch('/quit', { method: 'POST' }).catch(() => {});
  lbl.className = 'label';
  lbl.textContent = 'ĐÃ TẮT & NHẢ WEBCAM';
  det.textContent = 'Bạn có thể đóng tab này.';
}
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space') { e.preventDefault(); runTest(); }
});
</script>
</body>
</html>
"""


def _open_webcam(camera_id: int) -> cv2.VideoCapture:
    backends = (
        (("DSHOW", cv2.CAP_DSHOW), ("MSMF", cv2.CAP_MSMF), ("ANY", cv2.CAP_ANY))
        if sys.platform == "win32" else (("ANY", cv2.CAP_ANY),)
    )
    for name, backend in backends:
        cap = cv2.VideoCapture(camera_id, backend)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            ok, frame = cap.read()
            if ok and frame is not None:
                print(f"Backend opened: {name} ({frame.shape[1]}x{frame.shape[0]})", flush=True)
                return cap
        cap.release()
    raise RuntimeError(f"Cannot open webcam index {camera_id}")


class CameraState:
    def __init__(self, model_path: Path, camera_id: int, interval: float, min_sharpness: float | None):
        self.bundle = load_v2_bundle(model_path)
        self.sharpness = float(min_sharpness if min_sharpness is not None else self.bundle.get("min_sharpness", 20.0))
        use_onnx = self.bundle["policy"] in ("onnx_only", "hybrid_frame_logreg")
        intra_threads = self.bundle.get("intra_threads", 2 if use_onnx else None)
        onnx_path = self.bundle.get("onnx_path", DEFAULT_ONNX_PATH)
        self.extractor = AI2V2Extractor(use_onnx=use_onnx, onnx_path=onnx_path, min_sharpness=self.sharpness,
                                        intra_threads=intra_threads)
        self.cap = _open_webcam(camera_id)
        self.interval = float(interval)
        self.lock = threading.Lock()
        self.infer_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.latest_frame = None
        self.latest_jpeg = None
        self.server = None
        self.thread = threading.Thread(target=self._pump, daemon=True)
        self.thread.start()

    def _pump(self):
        while not self.stop_event.is_set():
            ok, frame = self.cap.read()
            if ok and frame is not None:
                if frame.shape[1] != 640:
                    frame = cv2.resize(frame, (640, max(1, round(frame.shape[0] * 640 / frame.shape[1]))))
                enc_ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                with self.lock:
                    self.latest_frame = frame
                    if enc_ok:
                        self.latest_jpeg = buf.tobytes()
            time.sleep(0.02)

    def test_three(self) -> dict:
        frames = []
        last_cap = 0.0
        deadline = time.monotonic() + 4.0
        while len(frames) < 3 and time.monotonic() < deadline:
            now = time.monotonic()
            if not frames or now - last_cap >= self.interval:
                with self.lock:
                    snap = None if self.latest_frame is None else self.latest_frame.copy()
                if snap is not None:
                    frames.append(snap)
                    last_cap = now
                    continue
            time.sleep(0.015)
        with self.infer_lock:
            res = predict_triplet_v2(self.bundle, self.extractor, frames)
        print(json.dumps(res, ensure_ascii=False), flush=True)
        snaps = []
        for frm in frames:
            small = cv2.resize(frm, (200, max(1, round(frm.shape[0] * 200 / frm.shape[1]))))
            ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
            if ok:
                snaps.append(base64.b64encode(buf.tobytes()).decode("ascii"))
        out = dict(res)
        out["snapshots"] = snaps
        return out

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=2.0)
        self.cap.release()
        self.extractor.close()


def make_handler(state: CameraState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, payload: dict, status: int = 200):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/":
                data = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif self.path == "/status":
                self._send_json({
                    "policy": state.bundle["policy"],
                    "threshold": state.bundle["threshold"],
                    "min_sharpness": state.sharpness,
                })
            elif self.path == "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while not state.stop_event.is_set():
                        with state.lock:
                            jpg = state.latest_jpeg
                        if jpg is not None:
                            part = (
                                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                + str(len(jpg)).encode("ascii")
                                + b"\r\n\r\n" + jpg + b"\r\n"
                            )
                            self.wfile.write(part)
                            self.wfile.flush()
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path == "/test":
                self._send_json(state.test_three())
            elif self.path == "/quit":
                self._send_json({"ok": True})
                if state.server is not None:
                    threading.Thread(target=state.server.shutdown, daemon=True).start()
            else:
                self.send_error(404)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_ONNX_CONFIG)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--interval", type=float, default=0.25)
    parser.add_argument("--min-sharpness", type=float, default=None)
    parser.add_argument("--port", type=int, default=5055)
    args = parser.parse_args()

    state = CameraState(args.model, args.camera, args.interval, args.min_sharpness)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(state))
    state.server = server
    print(f"Serving at http://127.0.0.1:{args.port}", flush=True)
    print(f"Ready ({state.bundle['policy']} @ th={state.bundle['threshold']}).", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        state.close()


if __name__ == "__main__":
    main()
