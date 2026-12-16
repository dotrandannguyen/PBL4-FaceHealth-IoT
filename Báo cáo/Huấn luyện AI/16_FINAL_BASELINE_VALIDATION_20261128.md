# Buffalo-L original — baseline Validation seed 42

Trạng thái: **BASELINE_VALIDATION_COMPLETED**. Chạy trên CPU local bằng đúng split Validation mới. Không mở hoặc tính chỉ số Test.

## Dữ liệu và giao thức

- Manifest Validation: `dataset/digiface/splits_final_seed42_20261128/validation.jsonl`.
- 713 probe tổng: 355 known và 358 unknown; gallery có 5 ảnh.
- Mỗi model tự tạo embedding gallery, L2 normalize và dùng MAX Cosine.
- Threshold hiệu chỉnh riêng trên Validation, target FAR 1%. Bản sửa dùng phân bố điểm MAX Cosine theo từng unknown probe; mẫu số FAR là toàn bộ unknown probe. Tập Test không được mở.

## Kết quả đo

| Chỉ số | Đo được |
|---|---:|
| Threshold | 0.323279 |
| FAR Validation | 3/358 = 0.838% |
| Known identity accepted correctly | 330/355 = 92.958% |
| Known false reject | 25/355 = 7.042% |
| Known identity misidentification | 0/355 |
| Unknown correctly rejected | 355/358 = 99.162% |
| Open-set correct | 685/713 = 96.073% |
| Macro-F1 | 0.958944 |
| Probe without decision | 0/713 |

## Thời gian và model

- Backend: onnxruntime_cpu; CPU máy local (Intel Core i5-1235U; không có CUDA).
- Embedding: 718 ảnh, 0 lỗi; trung bình 153.155 ms/ảnh, p95 163.069 ms/ảnh.
- So khớp + tổng hợp metric: 25.847 ms tổng cho 713 probe.
- Model Buffalo-L: 174,383,860 bytes; SHA-256 `4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43`; embedding 512 chiều.

## Diễn giải

Đây là kết quả thăm dò trên DigiFace tổng hợp, không phải bằng chứng chất lượng trên nhân viên/webcam và không phải phép Test độc lập. FAR 3/358 có độ bất định đáng kể. Lượt baseline trước khi sửa cách hiệu chỉnh threshold được giữ nguyên trong thư mục `results/metrics/final_baseline_20261128_seed42_local`; số liệu ở báo cáo này đến từ lần chạy sau sửa và khớp đúng mẫu số unknown probe.

Nguồn JSON/CSV: `results/metrics/final_baseline_20261128_seed42_calibrated_local/buffalo_original_val_seed42_calibrated_local.json` và cùng thư mục. Ảnh gốc, manifest, model và production không bị sửa.
