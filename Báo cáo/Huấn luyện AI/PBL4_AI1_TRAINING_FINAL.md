# Báo cáo cuối — Huấn luyện AI1 PBL4

## Chương 1 — Bài toán

Nghiên cứu kiểm tra fine-tuning backbone nhận diện Buffalo để tạo embedding cho nhận diện mở. Mục tiêu là giữ đầu ra 512D, không đặt SVM/MLP làm recognizer cuối. Trạng thái: **CPU PILOT hoàn tất; GPU full experiment chưa chạy**.

## Chương 2 — Mô hình

Buffalo L dùng `w600k_r50.onnx`, SHA `4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43`, IResNet50 512D. Đã ánh xạ 237/237 initializer sang PyTorch và xác minh numerical parity. Input 112×112, BGR→RGB, scale `1/127.5`, mean `127.5`, float32 NCHW; embedding L2 normalized. ArcFace head chỉ dùng lúc training; export backbone không gồm head. SCRFD được dùng để phát hiện/căn chỉnh, không huấn luyện trong thí nghiệm. So khớp đánh giá: MAX Cosine.

## Chương 3 — Dữ liệu

Microsoft DigiFace-1M synthetic subset: 100 identities ×72 = 7.200 raw; 7.200 raw đọc được; 7.182 aligned 112×112, 18 bỏ qua có lý do (16 no-face, 2 multi-face). Train 4.309 rows/60 identities; validation 60 rows/20 IDs; test 60 rows/20 IDs; mỗi eval có 15 registered +5 unknown identities. Audit không thấy leakage identity/path/hash. Không có session metadata. Nhóm ghi nhận R-UDA chỉ cho nghiên cứu computational phi thương mại; cấm dùng dữ liệu/kết quả cho commercial offering hoặc cải thiện sản phẩm/dịch vụ. Phân phối lại data yêu cầu attribution và ràng buộc downstream recipient. Điều khoản: https://github.com/microsoft/DigiFace1M/blob/main/LICENSE.

## Chương 4 — Huấn luyện

Khởi tạo từ Buffalo đã xác minh. ArcFace scale64/margin0.5, classifier 5 train identities; AdamW LR 1e-05, wd 0.0005, cosine scheduler, partial layer4, seed 20261122. CPU pilot dùng 10 crop, 1 epoch, 5 optimizer steps; loss 32.29769783020019, backbone tensors changed 28, checkpoint `4340206adca8a4d00d9456af6d938c03972c242c59720e824488a5d1e9d214bf`. Đây là pilot thật có cập nhật backbone, không phải huấn luyện hoàn chỉnh.

## Chương 5 — Lựa chọn

Checkpoint chọn epoch 1 theo validation macro-F1. Mỗi model tự tạo gallery; threshold riêng calibrate với target FAR 1% chỉ trên validation. 30 genuine và 45 impostor similarity comparisons dùng khi hiệu chỉnh threshold; trên 15 unknown validation probes có 0 false accept (0.00%), nên độ bất định vẫn cao. Test không dùng để chọn.

## Chương 6 — Đánh giá

| Model / split | threshold val | known đúng | open-set | FAR | FRR | nhầm ID | unknown reject | no-decision | embed | match/probe | size | macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| buffalo_original / validation | 0.369880 | 29/30 (96.67%) | 97.78% | 0.00% | 3.33% | 0.00% | 100.00% | 0.00% | 154.863 ms | 0.136 ms | 166.31 MiB | 97.72% |
| buffalo_finetuned / validation | 0.346224 | 29/30 (96.67%) | 97.78% | 0.00% | 3.33% | 0.00% | 100.00% | 0.00% | 246.456 ms | 0.160 ms | 166.32 MiB | 97.72% |
| buffalo_original / test thăm dò | 0.369880 | 28/30 (93.33%) | 95.56% | 0.00% | 6.67% | 0.00% | 100.00% | 0.00% | 282.747 ms | 0.350 ms | 166.31 MiB | 95.44% |
| buffalo_finetuned / test thăm dò | 0.346224 | 28/30 (93.33%) | 95.56% | 0.00% | 6.67% | 0.00% | 100.00% | 0.00% | 365.461 ms | 0.287 ms | 166.32 MiB | 95.44% |

Summary CSV có macro precision, macro recall, macro F1 và per-class metrics. Known top-1 là đúng gallery ID trước threshold / toàn bộ known. Open-set là known nhận đúng + unknown reject đúng / toàn bộ probe. FAR=unknown accepted/all unknown; FRR=known trả UNKNOWN/all known; nhầm ID=known accepted thành registered ID sai/all known; NO_DECISION tính riêng và vẫn sai trong open-set accuracy. Test là held-out identity trong cùng DigiFace, chỉ thăm dò; không phải test external, người thật hay production. Pilot không cải thiện accuracy so với Buffalo gốc ở kết quả thăm dò. Latency validation của hai mô hình dùng backend khác nhau (ONNX Runtime/PyTorch), còn test dùng ONNX Runtime cho cả hai; timing baseline độc lập cũng dao động mạnh giữa hai lần chạy. Vì vậy chỉ ghi số đo quan sát được, không kết luận tốc độ ổn định từ các lần đo này.

## Chương 7 — Đóng góp

Thành phần pretrained là SCRFD và Buffalo IResNet50 ban đầu. Phần nghiên cứu triển khai ONNX→PyTorch mapping, ArcFace fine-tuning pilot, lựa chọn/đánh giá, khóa test, xuất ONNX và parity. Theo trạng thái production được cung cấp trong AGENTS.md, enrollment đã có nhưng pipeline recognition chính thức chưa hoàn thiện. Dự án training này không sửa hoặc tích hợp production. Các thuật toán hình học/quy tắc không phải huấn luyện trọng số.

## Chương 8 — Hạn chế/kết luận

Kiểm thử phần mềm: 55 tests; failures=0; errors=0; skipped=0; file=results/metrics/pipeline_runs/final_review4_20261124_pytest.xml. Đây không phải metric nhận diện.

Subset synthetic 100 IDs; pilot chỉ 5 IDs/10 ảnh/5 steps; không có session metadata hoặc dữ liệu nhân viên/webcam. Local không có CUDA. GPU notebook chưa xác minh trên GPU thật. Chưa có căn cứ nói model mới tốt hơn, chưa tích hợp production. Mọi số liệu lấy từ artifacts hiện có; không dùng kết quả giả.

Evidence: baseline JSON/CSV; `results/metrics/cpu_pilot/cpu_pilot_20261124_run01/`; `results/comparisons/cpu_pilot/cpu_pilot_20261124_run01/`; `results/charts/cpu_pilot/cpu_pilot_20261124_run01/`; checkpoint và ONNX paths trong report 09.
