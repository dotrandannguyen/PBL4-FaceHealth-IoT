# PBL4 Fine-tuned attendance system

This folder contains the application source, the Fine-tuned ArcFace model profile, and hardware integration code. It does not contain a production database dump, employee face images, embeddings, credentials, or runtime logs.

## Local services

- XAMPP MySQL/MariaDB: `127.0.0.1:3306`
- PHP web application: `http://127.0.0.1:8081`
- Camera relay: `http://127.0.0.1:5100`
- AI1: `http://127.0.0.1:5101/health`

Copy `.env.example` to `.env` and set local credentials. The expected application schema is `doan_chamcong_ai_finetuned_test`. The app account should have permissions only on that schema.

## Start

From PowerShell in this folder:

```powershell
.\scripts\start_test_clone.ps1 -ModelProfile finetuned -CameraSource webcam
```

The launcher starts the local web, camera, and AI services. Do not run a second XAMPP/MySQL instance on port 3306.

## Database

`database/pbl4_finetuned_schema.sql` is schema-only and has no employee/account rows. Apply migrations in `migration/` only after taking a verified backup of the intended local database. Never import this schema over an existing database without a backup.

## Face model and attendance status

The default profile is `buffalo_l_finetuned`; its 512-dimensional ONNX file is versioned with Git LFS. The configured recognition threshold is `0.387`. The AI service is currently `PREVIEW_ONLY`; the threshold has not been certified for real-world attendance. Kiosk auto-write remains disabled in the sample configuration. No real attendance result should be reported until recognition and attendance policies are validated.

## Tests

Use the Python test suite under `tests/` and PHP checks under `tests/`. Camera and human-recognition tests require a real device/person and are not implied to pass by unit tests. Do not commit `.env`, database dumps, face images, gallery data, or generated evidence.

### Chay PBL4 va xem log trong terminal (Windows)

Tu thu muc goc cua repository, chay `python run_pbl4.py` sau khi cai XAMPP, Python va cau hinh `.env` cua ung dung. Lenh hien thi log goc cua cac dich vu trong cung terminal. `Ctrl+C` chi dung xem log, khong tat cac dich vu.

### Lịch nghỉ, phép năm và yêu cầu nhân viên

- **Cài mới:** dùng schema chính [20 bảng](database/pbl4_finetuned_schema.sql). Không có tài khoản, ảnh hay dữ liệu nhân viên thật.
- **Nâng cấp bản đang dùng:** sao lưu cấu trúc, rồi chạy [migration thêm 3 bảng](database/leave_management_migration.sql) trên đúng MariaDB của dự án. Không import lại schema cài mới lên CSDL hiện có.
- **Quản trị → Nghỉ & yêu cầu:** đặt lịch nghỉ chung, tính phép từ mức cơ bản, thâm niên và số tháng đủ điều kiện đã xác nhận; xem và duyệt các yêu cầu.
- **Nhân viên → Yêu cầu của tôi:** xin nghỉ hoặc chọn phiên ca đã kết thúc để đề nghị bổ sung lượt thiếu. Giờ chấm đã có không bị ghi đè; lịch sử duyệt được lưu.
- **Tổng hợp công tháng:** nghỉ chung và phép đã duyệt không tính vắng ca. Phân ca tăng ca ngày nghỉ vẫn chấm công nếu được phân.

[Kiến trúc MVC](docs/KIEN_TRUC_MVC.md) mô tả luồng Controller → Service/BO → DAO và View.
