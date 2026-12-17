# AGENTS.md — PBL4 FaceHealth IoT (Team & AI Agent Guide)

This file provides authoritative instructions for AI coding agents (Antigravity, Codex, Claude Code, Cursor, Copilot) and team developers working on **PBL4-FaceHealth-IoT**.

---

## 1. Repository Architecture & Ownership Boundaries

- **`DoAn_ChamCong_AI_Finetuned_Test/`** — Active production/demo application:
  - PHP 8 MVC Web/Kiosk (`127.0.0.1:8081` via `index.php`)
  - Dedicated LAN-only IoT Device API (`0.0.0.0:8082` via `iot_api_router.php`, enabled with `-EnableIoTDeviceApi`)
  - Flask Camera Relay (`127.0.0.1:5100` via `camera_relay.py` -> `AI/Camera/relay.py`)
  - Python AI1 Recognition Service (`127.0.0.1:5101` via `ai_service.py`, `buffalo_l_finetuned` / `iresnet50_arcface_final.onnx`, threshold `0.387`)
  - XAMPP MariaDB (`127.0.0.1:3306`, database `doan_chamcong_ai_finetuned_test`, scoped app user `pbl4_finetuned_app`)
- **`ESP32-CAM/`** & **`IoT_Integration/`** — **Active physical hardware firmware** verified on real boards:
  - **Node 1 (`ESP32-CAM/`):** AI-Thinker ESP32-CAM (OV2640). Serves On-Demand MJPEG stream at `http://esp32cam.local:81/stream` and Captive Portal (`ESP32-CAM-CONFIG`, WPA2-PSK) at `http://192.168.4.1/`.
  - **Node 2 (`IoT_Integration/esp8266_max30102/`):** NodeMCU ESP8266 + MAX30102 + LCD 1602 + DFPlayer Mini.
  - **DO NOT overwrite physical pin assignments or merge I2C buses:**
    - MAX30102 I2C bus (3.3V): **`D1` (SCL), `D2` (SDA)**
    - LCD 1602 I2C bus (`0x27`): **`D6` (SCL), `D7` (SDA)**
    - DFPlayer Mini (TX-only 9600 baud via 1kΩ resistor): **`D5` (GPIO 14)**
  - *(Note: `Phần cứng/` is a reference archive; real hardware builds/flashes from `ESP32-CAM/` and `IoT_Integration/`.)*

---

## 2. Two Operating Modes (Zero Regression for Webcam-Only Developers)

1. **Default Team Webcam Mode (no hardware required):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File "DoAn_ChamCong_AI_Finetuned_Test\scripts\start_test_clone.ps1"
   ```
   - Sets `AI1_CAMERA_SOURCE=webcam` and `KIOSK_TOUCH_TO_WAKE=0`.
   - Kiosk (`/?action=man-hinh-cham-cong`) auto-scans continuously with the laptop webcam — identical to team defaults.

2. **Full IoT Hardware Mode (ESP32-CAM + ESP8266 MAX30102):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File "DoAn_ChamCong_AI_Finetuned_Test\scripts\start_test_clone.ps1" -ModelProfile finetuned -CameraSource esp32 -Esp32StreamUrl http://esp32cam.local:81/stream -EnableIoTDeviceApi
   ```
   - Sets `AI1_CAMERA_SOURCE=esp32`, `KIOSK_TOUCH_TO_WAKE=1`, and starts the dedicated LAN IoT API listener on `0.0.0.0:8082`.
   - **Touch-to-Wake (`KIOSK_TOUCH_TO_WAKE=1`):**
     - When idle, Kiosk stays in Standby and `AI/Camera/relay.py` auto-releases the ESP32-CAM stream after `6s` idle so ESP32-CAM cools down in `WIFI_PS_MIN_MODEM`.
     - When an employee places a finger on MAX30102, ESP8266 calls `POST http://<PC-LAN-IP>:8082/api/iot/start` (`X-Device-Token`, `{}`).
     - `DeviceApiController::iotStart()` wakes Kiosk preview (`runtime/kiosk_touch_trigger.json`), retries cold-start ESP32-CAM capture (`5×450ms`) and `AI1_BUSY` (`4×500ms`), runs AI1 recognition, issues an opaque 32-hex `session_id` via `IoTHealthSessionStore`, and updates Kiosk UI with the result — **without** starting a competing second AI1 session.
     - ESP8266 measures 3 real beats (anti-div-0 `300 <= ibi <= 1500`, never fabricates fake BPM/SpO2) and calls `POST :8082/api/iot/biometrics` to persist into `LichSuSucKhoe`.
   - **Face Enrollment Priority:** Whenever Admin starts face enrollment (`ENROLLING`, `AWAITING_CONFIRMATION`, `MANUAL_FALLBACK`), Kiosk ALWAYS keeps the camera streaming continuously across all 5 poses until `COMPLETED`, `CANCELLED`, or `IDLE`.

---

## 3. Critical Security & Secret Hygiene Rules

1. **Never commit secrets:** `**/local_config.h` and `.env` are gitignored. Never put real `DEVICE_API_TOKEN`, Wi-Fi credentials, or DB passwords into `.ino`, `.h`, `.php`, `.py`, or `.md` files. Always use `local_config.h.example`.
2. **Preserve `:8082` IoT API security boundary (`iot_api_router.php` + `DeviceApiController.php`):**
   - Accepts **only** `POST /api/iot/start`, `POST /api/iot/biometrics`, `POST /api/iot/abort`.
   - Rejects Cloudflare proxy headers (`HTTP_CF_*` -> `403 DEVICE_API_LOCAL_ONLY`) and non-private IPs.
   - Requires `X-Device-Token` (`>= 32` chars, constant-time `hash_equals`).
   - Forbids client-supplied `ma_nv` (`422 CLIENT_IDENTITY_FORBIDDEN`); legacy `/api/device/sensor` must stay `410 Gone`.
   - Never expose `:8082`, `:5100`, `:5101`, or ESP32-CAM `:81` to the public Internet / Cloudflare Tunnel.
3. **If exposing Web `:8081` via Cloudflare Tunnel in the future:**
   - First guard `AiController::isLoopbackRequest()` (`?action=internal_face_gallery`) and `KioskController::requireKioskAccess()` (`?action=man-hinh-cham-cong`) to reject or require Admin login when proxy headers (`HTTP_CF_RAY`, `HTTP_CF_CONNECTING_IP`, `HTTP_X_FORWARDED_FOR`) are present, because `cloudflared` arrives from `127.0.0.1`.
4. **Preserve MVC boundaries:** Never put SQL/PDO in `Controller/`, `Service/`, or `View/` (enforced by `tests/test_mvc_boundaries.php` and `tests/test_mvc_architecture.php`).

---

## 4. Key Bug Fixes & Invariants (Do Not Regress)

- **`Controller/DeviceApiController.php` (`iotStart()`):**
  - Canonical Fine-tuned ONNX SHA-256 is `38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373` (fixed upstream 1-char typo `...25edac5ee...`).
  - AI1 `state === 'ABORTED'` (`NO_FACE` / `BLUR`) returns HTTP `200 {ok:true, matched:false, state:'RETRY'}` (not `504`).
- **`Model/BO/FaceEmbeddingBO.php`:**
  - `replaceByEmployee()` must keep and forward its 6th parameter `?array $approvedManualReview = null` to `FaceEmbeddingDAO::replaceByEmployee()` so Admin manual duplicate review confirmation saves cleanly.
- **ESP32-CAM AI tolerances (strictly gated on `AI1_CAMERA_SOURCE=esp32`):**
  - `camera_source.py` (`stale_seconds=2.0`), `ai_service.py` (`_select_foreground_faces`, `min_sharpness=12.0`), `face_engine.py` (`brightness 25..240`, `sharpness >= 12`), `Standalone/config.py` (slightly wider pose bounds for OV2640). Webcam defaults remain untouched.

---

## 5. Full Technical Handoff & Verification Commands

See **[DoAn_ChamCong_AI_Finetuned_Test/docs/IOT_HARDWARE_INTEGRATION_HANDOFF.md](DoAn_ChamCong_AI_Finetuned_Test/docs/IOT_HARDWARE_INTEGRATION_HANDOFF.md)** for the full sequence diagram, file-by-file change matrix, DB migration checklist, hardware flashing guide, and automated test + defensive pentest commands.
