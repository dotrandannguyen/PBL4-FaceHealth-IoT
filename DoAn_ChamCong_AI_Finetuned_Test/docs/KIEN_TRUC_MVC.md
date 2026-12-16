# Kiến trúc MVC của web PBL4

PBL4 chính là ứng dụng PHP trong thư mục này. Luồng một yêu cầu web:

~~~text
Trình duyệt → index.php → Controller → Service / BO → Model/DAO → MariaDB
                         ← View ← dữ liệu/kết quả từ Controller
~~~

- **Controller** đọc yêu cầu HTTP, kiểm tra quyền và CSRF, gọi nghiệp vụ, rồi chọn View/chuyển hướng.
- **View** hiển thị dữ liệu đã chuẩn bị. View có thể gọi tiện ích định dạng, không truy vấn hoặc ghi CSDL.
- **Model** gồm phần nghiệp vụ (Service/BO) và lưu trữ (DAO). DAO chạy SQL, bao gồm cả các khóa MariaDB. Service giữ quy tắc, điều phối giao dịch và gọi DAO. Kết nối PDO đi qua Model/Database.

Ví dụ: với đơn xin nghỉ, LeaveController xác thực nhân viên; LeaveManagementService và LeaveRules kiểm tra ca, ngày nghỉ, số dư và quyền duyệt; LeaveManagementDAO đọc/ghi MariaDB; View/leave hiển thị đơn và trạng thái duyệt.

Bổ sung công sử dụng ManualAttendanceService để xử lý, ManualAttendanceDAO để ghi lượt thiếu. Yêu cầu và lượt bổ sung được lưu cùng giao dịch; không thay đổi lượt quét đã có. WorkSessionAttendanceService dùng AttendanceRuntimeDAO để khóa theo nhân viên khi cập nhật phiên chấm công.

AI nhận diện (Python), thiết bị IoT, firmware và demo độc lập không phải các lớp của ứng dụng MVC PHP, và không bị đổi bởi việc tách lớp.
