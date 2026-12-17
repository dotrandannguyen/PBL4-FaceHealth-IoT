# IoT Hardware Integration Handoff (ESP32-CAM + ESP8266 + Server `:8082`)

Tài liệu kỹ thuật chi tiết cho team và AI agent nắm toàn bộ kiến trúc tích hợp phần cứng thật với `DoAn_ChamCong_AI_Finetuned_Test` (từ mốc `38177b3`), các lỗi đã vá, cách nạp firmware, cách chạy và bộ kiểm thử bắt buộc trước khi sửa đổi.

---

## 1. Kiến Trúc & Luồng Hoạt Động Toàn Trình (Full IoT Mode)

```mermaid
sequenceDiagram
    actor NV as Nhân viên
    participant ESP8266 as ESP8266 + MAX30102<br/>(D1/D2, LCD D6/D7, Loa D5)
    participant IOT as IoT API :8082<br/>(iot_api_router.php)
    participant KIOSK as Kiosk Web :8081<br/>(man_hinh_cham_cong.js)
    participant RELAY as Camera Relay :5100<br/>(relay.py)
    participant ESP32 as ESP32-CAM :81<br/>(OV2640 On-Demand)
    participant AI1 as AI1 Service :5101<br/>(ArcFace Fine-tuned 0.387)
    participant DB as MariaDB :3306<br/>(doan_chamcong_ai_finetuned_test)

    Note over KIOSK,ESP32: Chế độ nghỉ (KIOSK_TOUCH_TO_WAKE=1): Camera tắt, ESP32 dùng WIFI_PS_MIN_MODEM
    NV->>ESP8266: 1. Đặt ngón tay lên MAX30102
    ESP8266->>IOT: 2. POST /api/iot/start (X-Device-Token, {})
    IOT->>KIOSK: 3. Ghi runtime/kiosk_touch_trigger.json (RECOGNIZING)
    IOT->>RELAY: 4. captureSnapshot() (retry 5x450ms chống cold-start 503)
    RELAY->>ESP32: 5. Mở MJPEG :81/stream (WIFI_PS_NONE, bật LED đỏ)
    IOT->>AI1: 6. startRecognitionSession() (retry 4x500ms nếu AI1_BUSY)
    AI1-->>IOT: 7. Trả MaNV + HoTen (ngưỡng 0.387)
    IOT->>KIOSK: 8. Cập nhật kiosk_touch_trigger.json (RESULT)
    IOT-->>ESP8266: 9. Cấp session_id (32-hex) qua IoTHealthSessionStore
    NV->>ESP8266: 10. Giữ tay đo 3 nhịp tim thật (anti-div-0, không bịa số)
    ESP8266->>IOT: 11. POST /api/iot/biometrics {session_id, bpm, spo2}
    IOT->>DB: 12. HealthBO::recordDeviceReading() -> INSERT LichSuSucKhoe
    Note over RELAY,ESP32: Sau 6s không có yêu cầu preview, relay.py tự đóng stream -> ESP32 về Standby
```

---

## 2. Danh Sách File Đã Thay Đổi & Mục Đích

### A. Phần cứng (`ESP32-CAM/` & `IoT_Integration/`)
| File | Vai trò & Thay đổi chính |
| :--- | :--- |
| `ESP32-CAM/include/config.h` | Đổi AP mặc định sang **WPA2-PSK** (`ESP32-CAM-CONFIG` / `pbl4config2026`), hỗ trợ `#include "local_config.h"` (gitignored). |
| `ESP32-CAM/include/local_config.h.example` | Mẫu cấu hình AP cục bộ (không commit `local_config.h`). |
| `ESP32-CAM/src/stream_server.h` | `volatile bool is_streaming_active`, chỉ bật `WIFI_PS_MIN_MODEM` khi đang ở `WIFI_STA`, sửa `use-after-return` ở `/capture`, thêm `send_wait_timeout = 3` & `recv_wait_timeout = 3`. |
| `ESP32-CAM/src/main.cpp` | Tạm hoãn ESP-NOW nhắc lại và heartbeat khi `is_streaming_active == true` (triệt tiêu 503 theo chu kỳ 15s), tăng gói nhắc ESP-NOW lên 16 gói × 70ms phủ 13 kênh. |
| `IoT_Integration/esp8266_max30102/esp8266_max30102.ino` | Đọc `PBL4_DEVICE_TOKEN` từ `local_config.h` (gitignored), giao tiếp cổng `:8082` (`/api/iot/start`, `/api/iot/biometrics`, `/api/iot/abort`) qua `X-Device-Token` + `session_id` 32-hex, chống chia 0 (`300 <= ibi <= 1500`), bỏ bịa `76 BPM / 98.5%`, phát `AUDIO_EARLY_RELEASE` khi đo thất bại 7s. |
| `IoT_Integration/esp8266_max30102/local_config.h.example` | Mẫu token thiết bị cục bộ (copy sang `local_config.h` và điền `DEVICE_API_TOKEN` 64 ký tự từ `.env`). |

### B. Phần mềm Server (`DoAn_ChamCong_AI_Finetuned_Test/`)
| File | Lý do sửa |
| :--- | :--- |
| `Controller/DeviceApiController.php` | Sửa lỗi gõ nhầm 1 ký tự SHA-256 (`...25edac5ee...` → `...25edac0ee...`), thêm retry cold-start camera (5×450ms) + retry `AI1_BUSY` (4×500ms), map `ABORTED` → `200 RETRY`, cập nhật `runtime/kiosk_touch_trigger.json`. |
| `Model/BO/FaceEmbeddingBO.php` | Bổ sung tham số thứ 6 `?array $approvedManualReview = null` và truyền xuống `FaceEmbeddingDAO::replaceByEmployee()`. |
| `Controller/KioskController.php`, `View/attendance/kiosk.php`, `index.php`, `public/js/man_hinh_cham_cong.js` | Thêm `GET /?action=kiosk_touch_status` và công tắc `KIOSK_TOUCH_TO_WAKE` (chỉ bật khi chạy kèm `-EnableIoTDeviceApi`; chế độ webcam mặc định giữ nguyên 100%). Khi Đăng ký khuôn mặt mới, camera luôn chạy liên tục. |
| `AI/Camera/relay.py` | Tự nhả camera sau `CAMERA_IDLE_RELEASE_SECONDS` (mặc định `6.0s`) không có yêu cầu frame để ESP32-CAM tự về `Standby`. |
| `AI/Camera/camera_source.py`, `AI/Service/ai_service.py`, `AI/Recognition/face_engine.py`, `AI/Recognition/Standalone/config.py` | Tinh chỉnh riêng cho `AI1_CAMERA_SOURCE=esp32` (`stale_seconds=2.0`, `_select_foreground_faces` lọc mặt nền xa, `sharpness>=12`, `brightness 25..240`). Không thay đổi hành vi `webcam`. |
| `scripts/start_test_clone.ps1` | Đặt `KIOSK_TOUCH_TO_WAKE=1` khi truyền `-EnableIoTDeviceApi`, chấp nhận cả `pbl4_finetuned_app@127.0.0.1` và `pbl4_finetuned_app@localhost`. |

---

## 3. Hướng Dẫn Khởi Động & Nạp Firmware

### A. Chạy chế độ Webcam mặc định (cho dev không có mạch)
```powershell
powershell -ExecutionPolicy Bypass -File "DoAn_ChamCong_AI_Finetuned_Test\scripts\start_test_clone.ps1"
```

### B. Chạy chế độ Full IoT Hardware (ESP32-CAM + ESP8266)
1. Mở Firewall TCP `8082` 1 lần duy nhất (PowerShell Admin):
   ```powershell
   New-NetFirewallRule -DisplayName "PBL4 IoT API 8082" -Direction Inbound -Protocol TCP -LocalPort 8082 -Action Allow
   ```
2. Đảm bảo DB `doan_chamcong_ai_finetuned_test` (XAMPP `C:\xampp\mysql\data`) đã chạy đủ 3 migration:
   - `migration/20261203_work_sessions_multi_shift.sql`
   - `database/manual_attendance_migration.sql`
   - `database/leave_management_migration.sql`
3. Đảm bảo `.env` có `FACE_RECOGNITION_THRESHOLD=0.387` và `DEVICE_API_TOKEN` dài 64 ký tự khớp với `IoT_Integration/esp8266_max30102/local_config.h`.
4. Khởi động đủ 5 dịch vụ:
   ```powershell
   powershell -ExecutionPolicy Bypass -File "DoAn_ChamCong_AI_Finetuned_Test\scripts\start_test_clone.ps1" -ModelProfile finetuned -CameraSource esp32 -Esp32StreamUrl http://esp32cam.local:81/stream -EnableIoTDeviceApi
   ```

### C. Biên dịch & nạp lại firmware khi cần
- **ESP32-CAM (PlatformIO):**
  ```powershell
  pio run -t upload --upload-port COM11 -d ESP32-CAM
  ```
- **ESP8266 (Arduino CLI):**
  ```powershell
  # Copy IoT_Integration\esp8266_max30102\local_config.h.example -> local_config.h và điền DEVICE_API_TOKEN trước khi build
  arduino-cli compile --upload -p COM8 --fqbn esp8266:esp8266:nodemcuv2 IoT_Integration\esp8266_max30102
  ```

---

## 4. Bộ Kiểm Thử Bắt Buộc Sau Mọi Chỉnh Sửa

```powershell
# 1. PHP Unit, Security & MVC Boundary Tests
$php = 'C:\xampp\php\php.exe'
$r = 'DoAn_ChamCong_AI_Finetuned_Test\tests'
& $php "$r\test_device_api_auth.php"
& $php "$r\test_iot_health_session_store.php"
& $php "$r\test_mvc_architecture.php"
& $php "$r\test_mvc_boundaries.php"
& $php "$r\test_attendance_shift_lookup.php"
& $php "$r\test_work_session_attendance.php"
& $php "$r\test_leave_management_workflow.php"
& $php "$r\test_face_duplicate_checker.php"
& $php "$r\test_face_embedding_integrity.php"
& $php "$r\test_face_enrollment_duplicate_save.php"

# 2. Python AI1 Unit Tests
Set-Location DoAn_ChamCong_AI_Finetuned_Test
.\.venv\Scripts\python.exe -m unittest tests/test_face_model_profile.py tests/test_ai_service_face_test.py tests/test_enrollment_primary_face.py
```
