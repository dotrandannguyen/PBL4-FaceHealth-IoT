# 03 — Quy trình huấn luyện và đánh giá

Tài liệu này mô tả phương pháp và hiện trạng công cụ, không công bố kết quả nhận diện. Tính đến ngày 2026-11-22, chưa có dataset, chưa có lần fine-tuning và chưa có metrics về chất lượng.

## 1. Điều kiện khởi chạy

1. Kiểm tra model gốc bằng `scripts/verify_weights.py`; trạng thái phải `VERIFIED` và SHA-256 phải khớp.
2. Chỉ dùng ảnh có quyền xử lý phù hợp, tên danh tính giả danh, metadata session có thật.
3. Kiểm tra ảnh bằng `scripts/audit_dataset.py`, đọc báo cáo lỗi/trùng/blur/ánh sáng/mặt.
4. Căn chỉnh một mặt duy nhất bằng SCRFD local và InsightFace `norm_crop` 5 landmark, 112×112. Không thay channel order/scale.
5. Tạo split identity-disjoint; gallery/probe của người đăng ký phải đến từ các session riêng. Danh tính validation/test và người lạ không xuất hiện trong tập train.
6. Train chỉ cập nhật backbone IResNet50 và ArcFace head tạm thời. Lưu cấu hình, seed, hash weights, package versions, thiết bị, log theo epoch, checkpoint best/latest và số thay đổi tham số.

## 2. Vai trò các tập

- **Train:** danh tính và ảnh dùng tính ArcFace loss, backprop và cập nhật backbone.
- **Validation:** danh tính đăng ký chưa thấy trong train, có gallery và probe từ session khác. Một tập unknown riêng cung cấp probe không đăng ký. Dùng chọn epoch/checkpoint và hiệu chỉnh threshold.
- **Test:** danh tính registered và unknown độc lập với train/validation. Chỉ chạy sau `scripts/freeze_selection.py`; hash cấu hình, checkpoint và hai model phải giữ nguyên.

Chia theo session cần `dataset/raw/sessions.csv` với `path,session_id`. Nếu thiếu metadata, code chặn split thay vì giả định mọi ảnh đều khác phiên. Nếu số danh tính ít, code cảnh báo hoặc từ chối tạo split; không chuyển ảnh giữa tập để ép có metrics.

## 3. Chọn mô hình

Mỗi model tự tính embedding cho ảnh gallery và probe của chính nó. Model A dùng Buffalo L ONNX gốc; model B dùng backbone tinh chỉnh, ưu tiên ONNX sau khi export. Cả hai dùng preprocessing, gallery/probe, MAX Cosine và tập đánh giá giống nhau. Không trộn embedding của hai model.

Ngưỡng riêng từng model được chọn trên validation theo FAR mục tiêu trong `configs/evaluation.yaml`; chỉ sau đó mới áp dụng lên test. Validation macro F1 là tiêu chí chọn epoch mặc định. Training loss là chỉ số tối ưu hóa, không phải bằng chứng tổng quát hóa.

## 4. Định nghĩa chỉ số

- **Known identity accuracy:** probe registered dự đoán đúng identity / toàn bộ probe registered, gồm cả no-decision trong mẫu số.
- **Unknown false accept rate:** probe người lạ được nhận thành identity bất kỳ / toàn bộ unknown probe.
- **Known false reject rate:** probe registered bị trả UNKNOWN/NO_DECISION / toàn bộ known probe.
- **Misidentification rate:** probe registered được gán một identity sai / toàn bộ known probe.
- **No-decision rate:** probe không có embedding hợp lệ hoặc không có gallery cho identity / toàn bộ probe.
- **Macro precision/recall/F1:** tính theo class identity registered và UNKNOWN; no-decision được tính như một prediction sai và được báo riêng.
- **Embedding latency:** thời gian forward backbone trên ảnh aligned 112×112; CSV có mean/p95 theo từng ảnh.
- **Matching latency:** thời gian MAX Cosine offline mỗi probe.
- **Offline per-probe time:** embedding + matching trên crop đã căn chỉnh. Không đại diện thời gian webcam/đăng ký/phiên chấm công end-to-end.
- **Model size:** byte file ONNX inference; checkpoint PyTorch báo riêng vì có optimizer và ArcFace head trong khi ONNX không có.

Không loại bỏ im lặng ảnh lỗi; danh sách lỗi embedding, số gallery thiếu và tỷ lệ no-decision đi cùng kết quả. Dataset audit ghi số ảnh hỏng nhưng giữ nguyên nguồn.

## 5. Chống rò rỉ và khóa test

Identity roles được phân chia disjoint. Registered gallery/probe tách session. Các ngưỡng ứng viên và checkpoint được chọn chỉ từ validation. `test_selection.lock.json` lưu hash train config, evaluation config, checkpoint, Buffalo ONNX và ONNX tinh chỉnh. `evaluate.py --split test` từ chối chạy nếu thiếu lock hoặc file bị đổi.

Nếu sau khi xem test nhóm sửa mô hình/tham số, test hiện tại không còn là test cuối độc lập; cần thu thập hoặc dành một test cohort độc lập mới trước kết luận.

## 6. Lưu kết quả

Mỗi run train ghi YAML/config hash, seed, package versions, thiết bị, identity/image count, loss CSV, validation metric theo epoch, checkpoint selection và biểu đồ. Sau evaluation, JSON/CSV ghi threshold per model, counts, confusion counts, score distributions, thời gian và model size. Các biểu đồ được tạo từ file kết quả thực tế. Khi chưa có dữ liệu, không tạo loss curve, metrics hay confusion matrix mẫu.

## 7. Giới hạn hiện tại

Tính tương thích trọng số của model gốc đã được kiểm chứng bằng toán tử graph, parity tensor số học và gradient update. Chưa có ảnh mặt thật để kiểm tra preprocessing cuối-cuối. Chưa có dataset để lựa chọn augmentation, learning rate, số epoch, threshold FAR phù hợp hoặc đánh giá generalization. Máy kiểm tra không có CUDA khả dụng; fine-tuning ResNet50 CPU có thể chậm. Chưa có ONNX tinh chỉnh để kết nối ứng dụng production.

Không tự động tải dữ liệu sinh trắc học lên Colab/Drive. Trọng số public Buffalo có điều khoản phi thương mại; xem thông báo giấy phép trước khi phân phối hoặc triển khai.
