# Kiểm tra và đánh giá tập Test DigiFace độc lập theo danh tính

Ngày thực hiện: 2026-11-28
Dự án nghiên cứu: `C:\PBL4_ArcFace_Training`
Trạng thái: **ĐÃ ĐÁNH GIÁ TEST GIỮ LẠI THEO IDENTITY; ĐỘC LẬP THEO NGUỒN/DOMAIN CHƯA ĐƯỢC THIẾT LẬP**.

## 1. Phạm vi và an toàn

- Chỉ kiểm tra và ghi kết quả trong dự án huấn luyện. Không huấn luyện lại, không đổi checkpoint, ONNX, threshold hay selection lock.
- Không ghi, sửa hoặc đọc để sử dụng dữ liệu nhân viên/production; không thay đổi `C:\DoAn_ChamCong_AI`, MariaDB hoặc gallery production.
- DigiFace được xử lý local theo xác nhận R-UDA phi thương mại hiện có. Không tải ảnh lên Colab, Drive hay dịch vụ cloud.
- Điều khoản chính thức: [DigiFace-1M README](https://github.com/microsoft/DigiFace1M) và [Microsoft R-UDA](https://github.com/microsoft/DigiFace1M/blob/main/LICENSE). R-UDA giới hạn việc sử dụng vào nghiên cứu tính toán phi thương mại; không dùng Data/Results trong sản phẩm/dịch vụ thương mại hoặc để cải thiện chúng. Bản ghi trong dự án là xác nhận của nhóm, không phải chữ ký của Microsoft.

## 2. Audit dữ liệu và lịch sử sử dụng

Shard chính thức P1 có 2.000 thư mục danh tính, 72 ảnh mỗi danh tính, kích thước archive 2.938.553.163 byte. ZIP cũ của nhóm chứa 100 danh tính/7.200 ảnh raw và 7.182 ảnh aligned; các split cũ gồm Train 4.309 ảnh/60 ID, Validation 60 dòng/20 ID, Test thăm dò 60 dòng/20 ID. Split cuối đã train 5.744 ảnh/80 ID, Validation 718 dòng/10 ID và Test thăm dò 720 dòng/10 ID. Leakage audit lịch sử ghi nhận 100 ID cũ từng được đưa vào các vai trò train, validation hoặc test; Test cũ đã được xem trong phát triển.

Đã kiểm tra 5 dataset ZIP có trong `results/colab_bundles`: tất cả CRC PASS; mỗi archive chỉ có 100 nhãn danh tính cũ. Hai ZIP seed42 có 7.200 raw + 7.182 aligned; ba ZIP aligned cũ có 7.182 aligned. SHA-256 từng ZIP nằm trong [historical_dataset_zip_audit.json](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/historical_dataset_zip_audit.json).

Chọn 100 source identity numbers từ 1.900 danh tính P1 chưa dùng, seed tải `20261298`. Tập mới không giao identity/source-folder với 100 ID cũ hoặc bất kỳ identity nào trong các manifest train/validation/test cũ. Không chia lại ảnh cũ để gọi là Test mới.

| Kiểm tra | Kết quả |
|---|---:|
| ID đã có trong pool cũ | 100 |
| ID P1 chưa dùng trước khi lấy subset mới | 1.900 |
| ID mới cho Test | 100 |
| Giao ID với pool cũ / lịch sử manifest | 0 / 0 |
| Ảnh raw tải qua HTTP Range | 7.200/7.200 đọc được |
| Toàn archive 2,94 GB tải xuống | Không |
| Byte Range nhận | 253.593.238 byte, 243 request |
| Căn chỉnh SCRFD 320×320 thành công | 7.183 |
| Ảnh không phát hiện mặt | 17 |
| SHA-256 trùng raw/aligned với pool cũ | 0 / 0 |
| Ảnh mới bị loại khỏi manifest do pHash near-duplicate | 14 |
| Ảnh trong Test manifest cuối | 7.169 |

Near duplicate được gắn cờ bằng pHash 64-bit, Hamming distance ≤5; có 5 cặp raw cross-pool, 2 cặp aligned cross-pool và 4 cặp aligned nội bộ. Tổng 14 ảnh mới duy nhất bị loại khỏi manifest; không xóa file. pHash là heuristic sàng lọc, không phải bằng chứng hai ảnh là cùng một người.

Tiền xử lý dùng SCRFD và `face_align.norm_crop` 5 điểm, crop 112×112, theo cấu hình đã dùng cho model: BGR khi đọc ảnh; khi đưa vào ResNet đổi RGB và scale `[0,255]` về `[-1,1]`. Không có metadata phiên chụp nên không tuyên bố độc lập theo session.

## 3. Giao thức Test đã khóa trước khi chạy

- 50 danh tính known, 50 danh tính unknown.
- Gallery: 1 ảnh riêng cho mỗi known identity; ảnh còn lại là known probe. Ảnh unknown chỉ là unknown probe, không có trong gallery.
- 50 gallery, 3.537 known probes, 3.582 unknown probes; tổng 7.119 probes.
- Mỗi mô hình tự trích xuất embedding gallery riêng; L2 normalization và MAX Cosine.
- Threshold gốc Buffalo: `0.3232794404029846`; threshold fine-tuned: `0.25919216871261597`. Cả hai được giữ nguyên từ Validation cuối, không calibrate trên Test.
- Selection lock xác nhận Buffalo fine-tuned được chọn bằng Validation; Test không được dùng cho lựa chọn.
- Threshold được hiệu chỉnh trước đó với gallery 5 người known, còn Test này có 50 người known trong gallery. Vì threshold giữ nguyên theo yêu cầu, kết quả đồng thời cho thấy tác động khi gallery lớn hơn; không diễn giải FAR như cùng điều kiện cỡ gallery của Validation.

## 4. Kết quả đo thực tế

| Chỉ số | Buffalo-L gốc | Buffalo-L fine-tuned |
|---|---:|---:|
| Ngưỡng (đã khóa từ Validation) | 0,32327944 | 0,25919217 |
| Known accuracy | 3.288/3.537 = **92,96%** | 3.383/3.537 = **95,65%** |
| Unknown rejection | 2.337/3.582 = **65,24%** | 2.043/3.582 = **57,04%** |
| FAR | 1.245/3.582 = **34,76%** | 1.539/3.582 = **42,96%** |
| FRR (known bị từ chối thành UNKNOWN) | 125/3.537 = **3,53%** | 56/3.537 = **1,58%** |
| Known bị chấp nhận nhầm danh tính | 124/3.537 = **3,51%** | 98/3.537 = **2,77%** |
| Open-set accuracy | 5.625/7.119 = **79,01%** | 5.426/7.119 = **76,22%** |
| Macro-F1 | **0,81555** | **0,80491** |
| Lỗi embedding / NO_DECISION | 0 | 0 |
| ONNX bytes | 174.383.860 | 174.400.051 |
| Thời gian embedding ONNX CPU | 257,03 ms/ảnh | 268,97 ms/ảnh |
| Thời gian so khớp CPU | 0,735 ms/probe | 0,333 ms/probe |

Open-set accuracy = (known đúng + unknown bị từ chối đúng) / mọi probe. FAR = unknown bị chấp nhận vào gallery / mọi unknown probes. FRR = known bị từ chối thành UNKNOWN / mọi known probes. Lỗi trích xuất được báo riêng, không gộp thành UNKNOWN. Macro-F1 lấy trung bình đều trên 50 lớp known và lớp UNKNOWN. Các con số thời gian đo bằng ONNX Runtime CPU local, batch 8/2 threads; không đại diện tốc độ production.

Fine-tuned tăng Known accuracy 2,69 điểm phần trăm, giảm FRR 1,95 điểm và giảm nhầm danh tính 0,74 điểm; đồng thời FAR tăng 8,21 điểm, unknown rejection giảm 8,21 điểm, open-set accuracy giảm 2,80 điểm và Macro-F1 giảm 0,01064. Trên phép thử này Buffalo gốc có open-set accuracy, Macro-F1, FAR và latency embedding tốt hơn; fine-tuned chỉ tốt hơn trên known-person accuracy/FRR/misidentification. Không có căn cứ để kết luận fine-tuned tốt hơn tổng thể hoặc phù hợp chấm công.

## 5. Giới hạn và kết luận

Đây là Test held-out theo danh tính và file ảnh; không phải test độc lập theo nguồn dữ liệu. Toàn bộ dữ liệu vẫn do cùng DigiFace P1/generator tổng hợp tạo ra. Kết quả không xác nhận hiệu năng trên khuôn mặt nhân viên, webcam, ánh sáng thực tế hay database attendance. Số probe lớn giúp mô tả tập tổng hợp này, nhưng không loại bỏ domain gap.

Theo các số đo hiện có, **giữ Buffalo-L gốc**. Không tích hợp fine-tuned vào production. FAR cao ở cả hai model khi dùng threshold được calibrate với gallery nhỏ; đặc biệt fine-tuned có FAR cao hơn. Nếu cần kết luận về độ an toàn của ngưỡng cho gallery vận hành, cần validation có quy mô gallery phù hợp và một nguồn Test khác có giấy phép rõ ràng; không được chỉnh threshold bằng Test này rồi báo lại đây là đánh giá độc lập.

## 6. Artifacts

- Test manifest JSONL/SHA-256: [test_manifest.jsonl](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/test_manifest.jsonl) — `dd476098035a7aa45dfb1a9405b68c9d726808a4fcf34ef81a9dd63b550c5caa`
- CSV manifest: [test_manifest.csv](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/test_manifest.csv)
- Protocol lock: [protocol_lock.json](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/protocol_lock.json)
- Leakage: [leakage_report.json](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/leakage_report.json)
- pHash audit: [near_duplicate_audit.json](../dataset/digiface/independent_test_protocol_p1_seed42_20261128/near_duplicate_audit.json)
- Metrics and comparison: [metrics.json](../results/independent_test_p1_seed42_20261128_run01/metrics.json), [model_comparison.csv](../results/independent_test_p1_seed42_20261128_run01/model_comparison.csv)
- Predictions, confusion matrices and report: `results/independent_test_p1_seed42_20261128_run01/`
- Scripts used: `scripts/prepare_independent_digiface_test.py`, `scripts/evaluate_independent_digiface_test.py`
- Artifact SHA-256 list: [artifact_sha256.json](../results/independent_test_p1_seed42_20261128_run01/artifact_sha256.json); all 7 listed artifact hashes and the Test manifest hash verified.
