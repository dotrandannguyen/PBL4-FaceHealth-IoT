# AI2 v2 dùng ba ảnh chấm công

## Kết quả

| Đánh giá trên 240 bộ ba của 5 người | Accuracy toàn bộ | Accuracy trên mẫu có kết quả | Unknown | Recall Fatigue | Báo nhầm Normal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fine-tuned, bộ lọc cũ | 74,58% (179/240) | 83,64% (179/214) | 10,83% (26/240) | 60,00% | 10,00% |
| Fine-tuned, bộ lọc theo AI1 | 74,58% (179/240) | 83,26% (179/215) | 10,42% (25/240) | 60,00% | 10,83% |

Trên 214 bộ ba mà cả hai cấu hình đều chấp nhận, kết quả giống nhau, đúng 179 bộ ba. Cấu hình theo AI1 nhận thêm một mẫu có nhãn Normal ở cấp video và báo Fatigue. Trên 576 bộ ba validation, trung vị với ngưỡng 0,75 giữ được Accuracy 69,62% toàn bộ, 70,60% trên mẫu có kết quả và Unknown 1,39%. Chính sách dùng thêm điểm thấp nhất hoặc di chuyển ngưỡng không cải thiện đồng thời Recall và tỷ lệ báo nhầm. Giữ ngưỡng và trọng số cũ, xuất cấu hình chất lượng ảnh mới để thử độc lập.

## Phân tích 35 lỗi

- Có **12 báo nhầm Normal** và **23 bỏ sót Fatigue** theo nhãn video.
- **7/35** có góc cúi hoặc ngẩng 10–25° ở ít nhất một ảnh. Tỷ lệ này gần với **34/179** ở nhóm đoán đúng. Cả 35 lỗi có góc quay trái/phải dưới 10°. Dữ liệu này chưa cho thấy quay nhẹ là nguồn lỗi chính.
- **1/35** có tín hiệu mắt nhắm ở đúng một ảnh, thuộc nhóm bỏ sót Fatigue. Cả 12 báo nhầm Normal đều có điểm dấu hiệu nhắm mắt dưới 0,55 ở cả ba ảnh. Nhãn tự báo cáo cấp video chưa xác nhận thời điểm chớp mắt thật.
- Cả 35 lỗi có EAR trung vị ≥0,19. 12 báo nhầm Normal có EAR trung vị từ 0,241 đến 0,297 và EAR tương đối trung vị gần 1,0 khi so với video Alert cùng người. Số liệu này chưa đủ để quy lỗi cho mắt nhỏ tự nhiên.
- **22/23** bộ ba Fatigue bị bỏ sót không có ảnh nào đạt ngưỡng dấu hiệu nhắm mắt và **0/23** có dấu hiệu ngáp theo bộ đo hiện tại. Cần nhãn độc lập cấp bộ ba để phân biệt bỏ sót dấu hiệu thật với các đoạn chưa biểu hiện mỏi dù video mang nhãn Drowsy.

## Chất lượng ảnh

AI1 lấy ba ảnh mới, kiểm tra khuôn mặt chính và độ nét, sau đó đối chiếu tính nhất quán danh tính. Luồng nhận diện không áp ngưỡng yaw hoặc pitch. AI2 có hai chế độ riêng cho luồng này.

- `ai1_camera` dùng cho demo với camera hoặc tái phát video. Khi có nhiều vùng mặt, AI2 nhận vùng lớn nhất nếu diện tích gấp ít nhất hai lần vùng đứng thứ hai. Độ nét đo trên ảnh gốc với ROI khuôn mặt chuẩn hóa về 128 × 160. Ngưỡng là 20 cho webcam, 12 khi cấu hình `camera_source: "esp32"`. ROI đến từ Face Landmarker, vì vậy đây là phép xấp xỉ bộ lọc dùng ROI SCRFD của AI1.
- `ai1_accepted` dành cho worker nhận đúng ba ảnh mà AI1 đã chấp nhận. Worker dùng quyết định độ nét đầu vào từ AI1. AI2 vẫn cần vùng mặt và landmark hợp lệ để tạo đầu vào cho model.

Hai chế độ giữ góc quay, độ mở mắt và độ mở miệng làm đặc trưng. Nhắm mắt, sụp mí và ngáp không kích hoạt từ chối ảnh. Ảnh thiếu, hai mặt cùng nổi bật hoặc lỗi landmark có thể trả `Unknown`. Chế độ `legacy` được giữ cho cấu hình cũ. AI1 và các cấu hình đang chạy chưa bị sửa.

## Quy trình đo

Đợt này giữ nguyên trọng số MobileViT-v2 Fine-tuned. Đường chuẩn là hồ sơ 240 bộ ba với trung vị điểm ONNX, ngưỡng 0,75, tính cả mẫu `Unknown` trong Accuracy toàn bộ. Cấu hình demo Fine-tuned trước đó đặt ngưỡng 0,65 và bật nhánh phân loại theo dấu hiệu.

Chín chính sách được so sánh trên 12 người không dùng để fit trọng số Fine-tuned, trong đó có bốn người của validation Fine-tuned trước đó. Các thử nghiệm chỉ đổi ngưỡng, việc dùng thêm dấu hiệu kết hợp, hoặc cách gộp trung vị với điểm thấp nhất. So với trung vị ở ngưỡng 0,75 trên cùng bộ lọc mới, chính sách được chọn phải giữ hoặc cải thiện Accuracy toàn bộ và Recall Fatigue, đồng thời giữ hoặc giảm FPR và tỷ lệ `Unknown`. Sau khi lưu chính sách vào `selection.json`, script đánh giá trên năm người lịch sử. Tập này đã được dùng báo cáo trước đó, nên kết quả chỉ dùng đối chứng, không thay cho một tập RGB độc lập mới.

Từ `pbl4-face-ai`, chạy bằng PowerShell. Checkpoint lưu theo từng video bên dưới `../.pbl4-run/ai2-v2/triplet-quality-audit/`.

```powershell
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -u -m src.ai2_v2_audit --workers 4
```

`historical_errors.csv` ghi mỗi lỗi theo nhãn video, thời điểm, điểm của ba ảnh, góc mặt và các dấu hiệu hình học. `evaluation.json` có Accuracy toàn bộ, Accuracy trên mẫu được đánh giá, Recall, FPR, `Unknown`, và so sánh trên các bộ ba mà cả hai bộ lọc đều nhận. `candidate_config.json` dùng lại file ONNX cũ và chỉ dùng cho thử nghiệm.

## Dữ liệu và Personal Baseline

EAR thấp chỉ mô tả độ mở mắt khi chụp. Muốn kiểm tra mắt nhỏ tự nhiên, cần tham chiếu độ mở mắt qua các lượt tỉnh táo, độc lập với lượt hiện tại. CSV đối chiếu với trung vị EAR video Alert cùng người để phân tích sai lệch hình học. Giá trị đó không tham gia suy luận, vì dữ liệu hiện có chưa có các lần chấm công Normal độc lập theo ngày. Một Personal Baseline dùng thực tế cần các bộ ba xác nhận Normal trước đó, lưu theo đúng người sau khi AI1 xác nhận danh tính và giữ nguyên nếu lần hiện tại bị từ chối. Người mới có thể dùng mô hình chung.

Tập crop Fine-tuned có 661 ảnh Normal mở mắt, 1 ảnh nói chuyện và 6 ảnh ngáp trong nhóm Fatigue ở tập train. Các mẫu Normal có chớp mắt, nhìn xuống, mắt hẹp tự nhiên và xoay nhẹ kèm nhãn độc lập là ưu tiên bổ sung. Nhãn hiện tại của UTA-RLDD chỉ mô tả trạng thái cấp video. Thêm dữ liệu có nhãn theo từng bộ ba thì mới có thể đánh giá hiệu quả của việc train lại trên các trường hợp này.

## Rà soát mù và nhập pilot RGB

`blind-review/index.html` hiển thị 35 lỗi lịch sử xen với 35 đối chứng đúng, ưu tiên ghép theo nhãn video và người. Mỗi bộ ba dùng đúng mốc frame của lần đánh giá đã lưu. Trang chỉ cho thấy mã ngẫu nhiên và ba ảnh theo trình tự. Giữ `review_key.json` riêng với người điều phối. Mỗi người rà soát dùng mã riêng, đánh giá dấu hiệu quan sát được và xuất một CSV. Hai người hoàn thành độc lập trước khi đối chiếu. Đây là mẫu chẩn đoán đã chủ động lấy nhiều lỗi, nên thống kê đồng thuận không dùng làm Accuracy mới và các ảnh này tiếp tục nằm ngoài dữ liệu train.

```powershell
$py = '../.pbl4-run/ai2-temporal/venv/Scripts/python.exe'
& $py -B -m src.ai2_v2_review --build-review
& $py -B -m src.ai2_v2_review --reviews C:\path\ai2-R01.csv C:\path\ai2-R02.csv
& $py -B -m src.ai2_v2_review --init-pilot
& $py -B -m src.ai2_v2_review --import-pilot ../.pbl4-run/ai2-v2/rgb-pilot/intake.csv
```

`rgb-pilot/intake.csv` nhận mã ẩn danh, mã lượt, nhóm `development` hoặc `test`, nguồn `ai1_webcam` hoặc `ai1_esp32`, đồng ý `yes`, tự báo cáo `normal`, `fatigue` hoặc `unsure`, ba timestamp tăng dần và ba đường dẫn JPEG. Đường dẫn ảnh tương đối tính từ CSV. Trình nhập kiểm tra ảnh đọc được, bản sao trùng nội dung và việc giữ mỗi người trong một nhóm. Mã lượt chỉ dùng lại khi dữ liệu giống hệt lần nhập trước, nên có thể tiếp tục nếu bị gián đoạn.

Luồng ghi bằng chứng AI1 hiện lưu `start/best/end`, trong đó `best` có thể trùng `start` hoặc `end`. Bộ này không bảo đảm là đúng ba khung đã chụp. Chỉ nhập khi có ba JPEG gốc theo thứ tự từ cùng một lượt và người tham gia đồng ý. Hiện mới có biểu mẫu và trình nhập local. Ảnh rà soát và ảnh pilot nằm trong `.pbl4-run`, không đưa vào GitHub.
