# Cơ sở dữ liệu PBL4 có AI2

- Cài mới: import `pbl4_finetuned_schema.sql` vào một cơ sở dữ liệu MariaDB trống. Schema có 19 bảng, bao gồm danh mục và lịch sử trạng thái AI2. Hai mã trạng thái được khởi tạo sẵn; không có dữ liệu nhân viên, tài khoản hoặc mẫu khuôn mặt.
- Hai bản schema trong thư mục này và trong ứng dụng có cùng nội dung. Chỉ import một bản.
- Cơ sở dữ liệu đang dùng: sao lưu trước. Nếu thiếu bảng nghỉ phép hoặc trạng thái AI2, dùng migration tương ứng trong [thư mục database của ứng dụng](../DoAn_ChamCong_AI_Finetuned_Test/database/). Không import schema cài mới đè lên dữ liệu cũ. Bản cập nhật không tự xóa các bảng đã có trên máy.

Mã nguồn vận hành dùng `FaceEmbedding_Finetuned`; mẫu từ mô hình gốc không được đưa vào bảng này. Không công khai bản sao lưu hoặc cấu hình kết nối riêng.
