# AI2 từ ba ảnh chấm công

## Chạy và kiểm thử độc lập

Chạy từ thư mục `pbl4-face-ai`. Quy trình dùng môi trường CPU đã có, kiểm tra video còn thiếu, đọc checkpoint theo clip rồi lưu model và báo cáo trong `../.pbl4-run/ai2-temporal/three-snapshot/`.

```powershell
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_triplet_train
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_triplet_infer first.jpg second.jpg third.jpg
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_triplet_infer --video ../.pbl4-run/ai2-temporal/videos/F3_36/0.mp4 --start-seconds 60
```

Ba ảnh được đưa vào theo thứ tự thời gian. `--stdio` nhận một danh sách JSON gồm đúng ba ảnh JPEG base64 trên mỗi dòng và trả một dòng JSON gồm nhãn, lý do và điểm Fatigue. Tiến trình nạp model một lần và có thể nhận nhiều bộ ảnh. Inference dùng Face Mesh và Random Forest, Extra Trees hoặc SVM đã được lựa chọn trên tập train. Tệp `metrics.json` ghi kết quả xác thực theo người và ma trận trước và sau ngưỡng, có cột `Unknown`.

## Hợp đồng với luồng chấm công

AI1 webcam yêu cầu độ phân giải 640 × 480 từ camera. Dịch vụ nhận đúng ba gói ảnh có số thứ tự tăng, lọc độ cũ tối đa 0,75 giây cho webcam và mặc định 2 giây cho ESP32. Nó áp dụng mức độ nét tối thiểu 20 cho webcam và 12 cho ESP32. Vòng lấy ảnh dùng mốc chờ 0,25 giây tính từ timestamp của ảnh trước. Thời gian suy luận và việc đợi khung mới có thể khiến khoảng cách thực dài hơn. Sau đó AI1 kiểm tra độ nhất quán embedding và dùng ảnh nét nhất để đối sánh. Hàm nhận diện không có điều kiện loại ảnh theo độ mở mắt hoặc cúi nhẹ.

Khi thử nối với kiosk, bên gọi chuyển ba JPEG được chấp nhận theo đúng thứ tự, từ bộ nhớ sau khi AI1 hoàn tất. Dữ liệu ảnh xuất theo tên start, best, end có thể trùng ảnh khi best là start hoặc end. Worker AI2 chạy ngoài đường xử lý chấm công, trả thông tin thử nghiệm riêng, không tham gia quyết định danh tính hoặc ghi nhận giờ công. Ứng viên hiện chạy độc lập.

## Dataset và giới hạn đánh giá

Tập train dùng lại 30 người có video local. Tập test gồm năm người mới, giữ ngoài lựa chọn model và ngưỡng. Checkpoint temporal cung cấp mốc giây bắt đầu. Chỉ giải mã một đoạn giới hạn và chạy Face Mesh trên các khung được chọn để lấy EAR từng mắt và số đo hình học còn thiếu. Các mẫu offline cách nhau xấp xỉ 0,25 giây, làm tròn lên theo FPS nguồn. Kiểm tra vùng mặt bằng Face Mesh và Laplacian là xấp xỉ bộ lọc AI1 vì chưa chạy lại SCRFD và so khớp định danh trên video UTA.

Nhãn Alert/Drowsy áp theo nhãn video do người tham gia báo cáo. Mọi nhóm ảnh lỗi trong tập test được giữ trong mẫu số và trả `Unknown`. Độ chính xác tính trên nhóm có kết quả cũng được xuất riêng. Độ mở mắt hoặc miệng nhất thời và góc cúi nhẹ không tự kích hoạt cảnh báo Fatigue. [Nguồn dữ liệu UTA-RLDD](https://sites.google.com/view/utarldd/home)
