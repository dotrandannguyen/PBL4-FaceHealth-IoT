# Hướng Dẫn Sơ Đồ Nối Dây Phần Cứng (ESP8266 + ESP32-CAM + MAX30102 + LCD 1602 + DFPlayer Mini)

Tài liệu này hướng dẫn chi tiết cách đấu nối chuẩn thực tế cho trạm chấm công và đo sức khỏe IoT gồm **ESP8266 NodeMCU**, **ESP32-CAM**, cảm biến **MAX30102**, màn hình **LCD 1602 I2C** và loa thông báo tiếng Việt **DFPlayer Mini (MP3-TF-16P V3.0)**.

---

## 1. Nguyên Tắc Cấp Nguồn & Lọc Nhiễu (Cực Kỳ Quan Trọng ⚠️)

- **ESP32-CAM** khi truyền video qua Wi-Fi và chụp ảnh tiêu thụ dòng đỉnh **350mA - 500mA**.
- **DFPlayer Mini + Loa 3W 8Ω** khi phát thông báo giọng nói tiêu thụ dòng đỉnh **250mA - 400mA**.
- **ESP8266** khi phát Wi-Fi tiêu thụ khoảng **150mA - 200mA**; **LCD 1602** khoảng **50mA**.
- **Nguồn cấp chuẩn**: Dùng Adapter **`5V - 2A`** (hoặc `5V - 3A`) cắm vào **giữa ray nguồn breadboard** (kẹp giữa cụm ESP32-CAM/ESP8266 và cụm DFPlayer Mini để phân tải hình sao).
- **Tụ lọc chống sụt áp (Brownout) & lọc nhiễu cao tần**:
  - Đặt **2 cặp tụ lọc** (`1000µF / 16V` tụ hóa + `104` tức `0.1µF` tụ gốm) trên ray nguồn `5V / GND`:
    1. **Cặp 1:** Đặt ngay sát nhánh nguồn của **ESP32-CAM + ESP8266 + LCD 1602**.
    2. **Cặp 2:** Đặt ngay sát nhánh nguồn của **DFPlayer Mini**.
  - **Cực tính tụ hóa `1000µF/16V`**: Chân có **vạch sọc trắng/xám (`-`)** bắt buộc cắm vào ray **`GND` (vạch Xanh `-`)**, chân còn lại cắm vào ray **`+5V` (vạch Đỏ `+`)**.
- **Cầu nối ray nguồn breadboard**: Nếu breadboard loại 830 lỗ có **khoảng ngắt đôi ở giữa** (hàng 30–33), bắt buộc nối **2 dây cầu bắc qua chỗ ngắt** (`Đỏ nửa trên ↔ Đỏ nửa dưới` và `Xanh nửa trên ↔ Xanh nửa dưới`).
- **An toàn khi nạp code qua USB**: Trước khi cắm cáp USB vào máy tính để nạp code hoặc khi chuyển sang cắm Adapter `5V-2A`, **tuyệt đối không cắm đồng thời cả Adapter `5V-2A` lẫn cáp USB**.

---

## 2. Bảng Cấu Hình Chân Nối (Pinout Mapping)

### A. Bo mạch ESP8266 NodeMCU (2 Bus I2C Độc Lập + Loa DFPlayer Mini)

> 💡 **Kiến trúc 2 Bus I2C tách rời**: Để triệt tiêu hoàn toàn hiện tượng nhiễu kéo áp `5V` từ module I2C LCD sang cảm biến sinh trắc `3.3V` MAX30102, firmware tách riêng **2 bus I2C độc lập** (`D1/D2` và `D6/D7`), còn chân `D5` dành riêng cho loa thông báo **DFPlayer Mini**.

| Thiết bị ngoại vi | Chân trên linh kiện | Chân nối trên ESP8266 | Ghi chú kỹ thuật |
| :--- | :--- | :--- | :--- |
| **1. Cảm biến MAX30102** *(Bus I2C 1 - 3.3V thuần)* | **VIN (VCC)** | **3V3** (3.3V) | Lấy từ chân `3V3` của ESP8266 (bảo vệ diode quang) |
| | **GND** | **GND** | Nối Mass chung toàn mạch |
| | **SCL** | **D1** (GPIO 5) | Xung nhịp I2C riêng cho MAX30102 (100kHz) |
| | **SDA** | **D2** (GPIO 4) | Dữ liệu I2C riêng cho MAX30102 |
| | **INT / IRD / RD** | *Bỏ trống* | Không nối (chạy chế độ FIFO Polling) |
| **2. Màn hình LCD 1602 I2C** *(Bus I2C 2 - Địa chỉ `0x27`)* | **VCC** | **+5V (Ray Đỏ / VIN)** | Cấp `5V` để đèn nền và chữ sáng rõ |
| | **GND** | **GND (Ray Xanh)** | Nối Mass chung |
| | **SCL** | **D6** (GPIO 12) | Xung nhịp I2C riêng cho LCD 1602 |
| | **SDA** | **D7** (GPIO 13) | Dữ liệu I2C riêng cho LCD 1602 |
| **3. Loa DFPlayer Mini** *(MP3-TF-16P V3.0)* | **VCC** (Chân 1) | **+5V (Ray Đỏ)** | Đặt sát cặp tụ `1000µF` + `104` |
| | **RX** (Chân 2) | **D5** (GPIO 14) | **Nối qua điện trở `1kΩ`** để khử ù/rè mức logic 3.3V-5V |
| | **TX** (Chân 3) | *Bỏ trống* | Chạy chế độ `TX-only` (`9600 baud`), không cần nối TX |
| | **SPK_1** (Chân 6) | **Dây Loa 1** | Nối ra loa mini `3W 8Ω` |
| | **GND** (Chân 7) | **GND (Ray Xanh)** | Nối Mass chung |
| | **SPK_2** (Chân 8) | **Dây Loa 2** | Nối ra loa mini `3W 8Ω` |

---

### B. Danh Sách File Âm Thanh Tiếng Việt Trên Thẻ Nhớ MicroSD (DFPlayer Mini)

- Định dạng thẻ nhớ: **FAT16 hoặc FAT32** (khuyến nghị thẻ `≤ 32GB`).
- Thư mục chứa file: `mp3/` ở thư mục gốc của thẻ nhớ:
  - `mp3/0001.mp3`: *"Xin chào, vui lòng giữ yên tay để đo sức khỏe"* (Khi đặt tay lên MAX30102)
  - `mp3/0002.mp3`: *"Chấm công thành công, xin cảm ơn"* (Khi hoàn tất đo và lưu CSDL)
  - `mp3/0003.mp3`: *"Nhấc tay quá sớm, vui lòng đặt lại tay"* (Khi rút tay trước 3 nhịp)
  - `mp3/0004.mp3`: *"Cảnh báo, chỉ số sức khỏe bất thường"* (Khi `BPM < 55`, `BPM > 110` hoặc `SpO2 < 94%`)
  - `mp3/0005.mp3`: *"Lỗi kết nối máy chủ, vui lòng thử lại"* (Khi lỗi mạng hoặc chưa nhận diện được mặt)
  - `mp3/0006.mp3`: *"Hệ thống đã sẵn sàng, mời đặt tay lên cảm biến"* (Khi khởi động & kết nối Wi-Fi thành công)

---

### C. Bo mạch ESP32-CAM (AI-Thinker OV2640 - Node 1)

| Chân trên ESP32-CAM | Kết nối đến | Ghi chú |
| :--- | :--- | :--- |
| **5V** | **+5V (Ray Đỏ)** | Lấy từ ray `5V-2A` (gần tụ `1000µF`), **tuyệt đối không cắm vào chân `3V3`** |
| **GND** | **GND (Ray Xanh)** | Chân `GND` ngay cạnh chân `5V`, nối chung Mass toàn hệ thống |
| **GPIO 33** | LED đỏ tích hợp | Báo trạng thái kết nối Wi-Fi (Tắt = Đã kết nối, Nháy = Đang chờ cấu hình) |

---

## 3. Sơ Đồ Nguyên Lý Khối (Block Diagram)

```text
                      ┌────────────────────────────────────┐
                      │      ADAPTER NGUỒN 5V - 2A         │
                      │   Dây (+) -> Ray Đỏ | Dây (-) -> GND│
                      └──────────┬───────────────────┬─────┘
                                 │ +5V               │ GND (Chung)
        ┌────────────────────────┼───────────────────┼────────────────────┐
        │ (Tụ 1000µF + 104 #1)   │                   │ (Tụ 1000µF + 104 #2)
        ▼                        ▼                   ▼                    ▼
┌───────────────┐      ┌───────────────────────────────────┐     ┌──────────────────┐
│   ESP32-CAM   │      │          ESP8266 NodeMCU          │     │  DFPlayer Mini   │
│ (Camera AI 1) │      │   (Cảm biến, LCD & Điều phối)     │     │ (MP3-TF-16P V3.0)│
│               │      │                                   │     │                  │
│ 5V  <─── +5V  │      │ VIN <─── +5V                      │     │ VCC   <─── +5V   │
│ GND <─── GND  │      │ GND <─── GND                      │     │ GND   <─── GND   │
└───────┬───────┘      │                                   │     │                  │
        │              │ D5 (GPIO 14) ───[ Trở 1kΩ ]───────┼────>│ RX (Chân 2)      │
   (Sóng ESP-NOW       │                                   │     │ SPK_1 ──┐        │
   đồng bộ Wi-Fi)      │ 3V3 / GND / D1(SCL) / D2(SDA)     │     │ SPK_2 ──┼─> LOA  │
        │              │       │                      │    │     └─────────┼────────┘
        └─────────────>│ D6(SCL) / D7(SDA)            │    │               │  3W 8Ω
                       └───┬──────────┬───────────────┼────┘               ▼
                           │          │               │
                           ▼          ▼               ▼
                  ┌──────────────────────┐   ┌──────────────────────┐
                  │     LCD 1602 I2C     │   │  CẢM BIẾN MAX30102   │
                  │  (Bus 2 - Đ/c 0x27)  │   │  (Bus 1 - Đ/c 0x57)  │
                  │                      │   │                      │
                  │ VCC <── +5V          │   │ VIN <── 3V3 (ESP8266)│
                  │ GND <── GND          │   │ GND <── GND          │
                  │ SCL <── D6 (GPIO 12) │   │ SCL <── D1 (GPIO 5)  │
                  │ SDA <── D7 (GPIO 13) │   │ SDA <── D2 (GPIO 4)  │
                  └──────────────────────┘   └──────────────────────┘
```
