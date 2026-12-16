# 08 — Buffalo baseline validation

Model `models/original/buffalo_l/w600k_r50.onnx`, SHA-256 `4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43`, 166.31 MiB, ONNX Runtime CPU, 512D. Validation gallery 15, known probes 30, unknown 15. Threshold `0.369880021`, hiệu chỉnh trên validation với target FAR 1.0%. Có 30 genuine và 45 impostor comparisons được dùng để hiệu chỉnh. Ở 15 unknown probe, quan sát 0 false accept (0.00%); mẫu nhỏ nên bất định cao.

| Metric | Số đo | Định nghĩa/mẫu số |
|---|---:|---|
| Known top-1 | 29/30 (96.67%) | đúng gallery identity trước threshold / known |
| Known accepted correctly | 29/30 (96.67%) | đúng danh tính accepted / known |
| Open-set accuracy | 44/45 (97.78%) | known đúng + unknown reject / mọi probe |
| FAR | 0/15 (0.00%) | unknown accepted / unknown |
| FRR | 1/30 (3.33%) | known trả UNKNOWN / known |
| Misidentification | 0/30 (0.00%) | known accepted thành ID sai / known |
| Unknown rejection | 15/15 (100.00%) | unknown trả UNKNOWN / unknown |
| No-decision | 0/45 (0.00%) | probe không có quyết định, báo riêng |
| Macro precision / recall / F1 | 99.61% / 96.88% / 97.72% | lớp UNKNOWN và các lớp identity trong tập eval |

Mean model inference 801.083 ms, p95 1037.745 ms. Matching 0.377 ms/probe. Có 0 embedding failures. Đây là synthetic-to-synthetic thăm dò, không phải bằng chứng nhân viên/webcam. Nguồn: `results/metrics/buffalo_baseline_validation.json` và CSV per-probe.
