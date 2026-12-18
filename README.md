# PBL4 · FaceHealth IoT

Hệ thống quản lý ca làm, chấm công nhận diện khuôn mặt và tích hợp cảm biến IoT.

## Chạy trên Windows

Web dùng Apache/PHP của XAMPP trên `127.0.0.1:8081`; launcher tự mở một phiên riêng, không cần mở thêm Apache từ bảng điều khiển XAMPP. Cấu hình Apache mặc định của XAMPP không bị sửa. AI và camera vẫn chạy bằng Python. Apache tiếp tục ghi log theo cấu hình của Apache.

1. Cài Python, XAMPP và Git LFS; lấy mô hình bằng lệnh git lfs pull.
2. Cài thư viện và cấu hình MariaDB theo [hướng dẫn ứng dụng](DoAn_ChamCong_AI_Finetuned_Test/README.md). Tự tạo .env từ .env.example; không đưa .env lên Git.
3. Từ thư mục gốc repo, chạy:

~~~powershell
python run_pbl4.py
~~~

Khi khởi động mới, Camera và AI có cửa sổ Python riêng, dùng đầu ra do từng chương trình tự in. Các dịch vụ đang chạy không bị khởi động lại. Có thể dùng START_PBL4.bat nếu muốn khởi động ẩn.

## Nội dung

| Phần | Thư mục |
|---|---|
| Ứng dụng chính | [Web, AI nhận diện và API](DoAn_ChamCong_AI_Finetuned_Test/) |
| Mô hình ONNX (Git LFS) | [Mô hình AI](DoAn_ChamCong_AI_Finetuned_Test/models/) |
| SQL và migration | [Cơ sở dữ liệu](Cơ%20sở%20dữ%20liệu/) |
| Mã, cấu hình và notebook huấn luyện | [Huấn luyện AI](Huấn%20luyện%20AI/) |
| ESP32-CAM và ESP8266/MAX30102 | [Phần cứng](Phần%20cứng/) |
| Tài liệu và số liệu | [Báo cáo](Báo%20cáo/), [Trình bày AI](Trình%20bày%20AI/) |
| Bổ sung chấm công, dữ liệu giả | [Demo độc lập](demo_manual_attendance/) |

Dataset, ảnh mặt, thông tin nhân viên, sao lưu, file cấu hình thật, log và môi trường ảo không được đồng bộ vào repo công khai. [Chi tiết phạm vi](PUBLISH_EXCLUSIONS.md).
