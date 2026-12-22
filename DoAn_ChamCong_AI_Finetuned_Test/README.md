# PBL4 Fine-tuned attendance system

This folder contains the application source, the Fine-tuned ArcFace model profile, and hardware integration code. It does not contain a production database dump, employee face images, embeddings, credentials, or runtime logs.

## Local services

- XAMPP MySQL/MariaDB: `127.0.0.1:3306`
- PHP web application: `http://127.0.0.1:8081`
- Camera relay: `http://127.0.0.1:5100`
- AI1: `http://127.0.0.1:5101/health`

Copy `.env.example` to `.env` and set local credentials. The expected application schema is `doan_chamcong_ai_finetuned_test`. The app account should have permissions only on that schema.

## Start

Web dùng Apache/PHP của XAMPP trên `127.0.0.1:8081`; launcher tự mở một phiên riêng, không cần mở thêm Apache từ bảng điều khiển XAMPP. Cấu hình Apache mặc định của XAMPP không bị sửa. AI và camera vẫn chạy bằng Python. Apache tiếp tục ghi log theo cấu hình của Apache.

From PowerShell in this folder:

```powershell
.\scripts\start_test_clone.ps1 -ModelProfile finetuned -CameraSource webcam
```

The launcher starts the local web, camera, and AI services. Do not run a second XAMPP/MySQL instance on port 3306.

## Database

`database/pbl4_finetuned_schema.sql` là schema vận hành 19 bảng của nhánh demo AI2 (kèm hai mã danh mục trạng thái AI2, không chứa tài khoản, dữ liệu nhân viên hoặc ảnh).
- **Cài mới:** tạo database MariaDB trống, chọn database đó rồi import [schema 19 bảng](database/pbl4_finetuned_schema.sql).
- **Nâng cấp:** sao lưu database đang dùng trước. Nếu thiếu bảng nghỉ/yêu cầu, import [migration nghỉ phép](database/leave_management_migration.sql) trước. Sau đó import [migration AI2](database/ai2_fatigue_migration.sql) trên đúng database của dự án. Không import lại schema cài mới đè lên dữ liệu cũ.
- Migration AI2 tạo `DanhMucBieuHien` và `LichSuTrangThai` nếu thiếu, thêm hai mã `1 = Bình thường` và `2 = Mệt mỏi` nếu chưa có; các nhãn và lịch sử đã có được giữ nguyên. Kết quả AI2 được đọc ở trang Sức khỏe. SQL chỉ chuẩn bị lưu trữ; AI2 vẫn cần cấu hình chạy riêng và không tự bật sau khi import.

## Face model and attendance status

The default profile is `buffalo_l_finetuned`; its 512-dimensional ONNX file is versioned with Git LFS. The configured recognition threshold is `0.387`. The AI service is currently `PREVIEW_ONLY`; the threshold has not been certified for real-world attendance. Kiosk auto-write remains disabled in the sample configuration. No real attendance result should be reported until recognition and attendance policies are validated.

## Tests

Use the Python test suite under `tests/` and PHP checks under `tests/`. Camera and human-recognition tests require a real device/person and are not implied to pass by unit tests. Do not commit `.env`, database dumps, face images, gallery data, or generated evidence.

### Chay PBL4 va xem log trong terminal (Windows)

Từ thư mục gốc repo, chạy `python run_pbl4.py`. Khi khởi động mới, Camera và AI mở hai cửa sổ Python riêng, không gom hoặc phát lại log. Apache và MySQL giữ chế độ chạy riêng. Ctrl+C trong cửa sổ Camera hoặc AI sẽ dừng chính tiến trình đó.

### Lịch nghỉ, phép năm và yêu cầu nhân viên

- **Cài mới:** dùng schema chính [19 bảng](database/pbl4_finetuned_schema.sql). Không có tài khoản, ảnh hay dữ liệu nhân viên thật.
- **Nâng cấp bản đang dùng:** sao lưu cấu trúc, rồi chạy [migration thêm 3 bảng](database/leave_management_migration.sql) trên đúng MariaDB của dự án. Không import lại schema cài mới lên CSDL hiện có.
- **Quản trị → Nghỉ & yêu cầu:** đặt lịch nghỉ chung, tính phép từ mức cơ bản, thâm niên và số tháng đủ điều kiện đã xác nhận; xem và duyệt các yêu cầu.
- **Nhân viên → Yêu cầu của tôi:** xin nghỉ hoặc chọn phiên ca đã kết thúc để đề nghị bổ sung lượt thiếu. Giờ chấm đã có không bị ghi đè; lịch sử duyệt được lưu.
- **Tổng hợp công tháng:** nghỉ chung và phép đã duyệt không tính vắng ca. Phân ca tăng ca ngày nghỉ vẫn chấm công nếu được phân.

[Kiến trúc MVC](docs/KIEN_TRUC_MVC.md) mô tả luồng Controller → Service/BO → DAO và View.


### Ghi chấm công tự động trên máy thử nghiệm Windows

Mặc định màn hình chỉ xem kết quả nhận diện. Sau khi chạy được bản Fine-tuned bằng XAMPP, muốn thử cả nhận diện và lưu giờ công trên máy này thì chỉnh **tệp `.env` riêng của máy**:

```ini
FACE_MODEL=finetuned
KIOSK_AUTO_PILOT_ENABLED=1
PBL4_LOCAL_CAMERA_ATTENDANCE=1
```

Mở lại màn hình Chấm công qua `http://127.0.0.1:8081/?action=man-hinh-cham-cong`, rồi dùng nhân viên thử đã đăng ký khuôn mặt và được phân ca. Chế độ này chỉ hoạt động từ máy đang chạy web, với tài khoản MySQL của bản thử nghiệm. Khi thành công, kiểm tra giờ vào hoặc ra trong bảng Chấm công; việc hiện tên chưa chứng minh đã lưu giờ. Đặt lại `PBL4_LOCAL_CAMERA_ATTENDANCE=0` và tải lại trang để ngừng ghi tự động.

Không đưa `.env`, ảnh, dữ liệu nhân viên hoặc bảng công lên Git. Cờ trên là lựa chọn thử ghi dữ liệu cục bộ, không chứng nhận độ chính xác AI trên camera thật và không bật chấm công từ máy khác qua mạng.

### Giờ chấm ra

Màn hình chấm công chỉ ghi giờ ra từ thời điểm ca kết thúc. Với ca qua đêm hoặc ca ghép, áp dụng mốc kết thúc của cả phiên. Bổ sung giờ ra và yêu cầu điều chỉnh cũng dùng giới hạn này. Các giờ vào/ra cũ được giữ nguyên; giờ ra cũ trước mốc kết thúc xuất hiện là dữ liệu bất thường, không có mục thống kê riêng.

### Cảnh báo trùng khi đăng ký khuôn mặt

Nếu muốn dùng cùng cách với bản chạy cục bộ, đặt `AI1_LOCAL_DUPLICATE_WARNING_ONLY=1` trong `.env` của máy (chỉ bản Fine-tuned với `APP_ENV=local` và MySQL cục bộ). Dưới 0,52979 chỉ hiện nút Lưu; từ ngưỡng đó trở lên quản trị viên phải xác nhận mới lưu được. Nếu thực sự là cùng một người, không dùng cùng khuôn mặt cho hai mã nhân viên vì có thể ghi công nhầm. Với một bản cài mới, lựa chọn này tắt mặc định.

### Phạm vi bản vận hành 19 bảng

Web dùng riêng `FaceEmbedding_Finetuned`. Mẫu của mô hình gốc không được trộn vào kho Fine-tuned. Cài mới từ schema ở trên; không import đè lên cơ sở dữ liệu hiện hữu. Bản này không tự xóa bảng cũ trên cơ sở dữ liệu đã cài. Quy tắc gộp ca cố định 30 phút; bảng CauHinhChamCong không còn được đọc hay kiểm tra. Nếu muốn dọn bản CSDL đang dùng, sao lưu trước rồi xóa riêng bảng này (DROP TABLE IF EXISTS CauHinhChamCong) trên đúng CSDL của dự án.

API kết nối, kiểm tra nhận ảnh trên tệp tạm và ba API IoT theo phiên vẫn giữ. Các API chẩn đoán ghi/đọc bảng kiểm thử đã ngừng và trả 404. Các tài liệu/ứng dụng đối chứng lịch sử không nằm trong quy trình cài bản 19 bảng.
