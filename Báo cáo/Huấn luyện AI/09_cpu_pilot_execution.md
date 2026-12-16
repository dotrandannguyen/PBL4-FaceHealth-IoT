# 09 — CPU pilot thật

State FINE_TUNING_COMPLETED; real-data flag True. Train pilot 5 IDs ×2 ảnh = 10 crops thật; 5 optimizer steps, 1 epoch, batch 2, LR 1e-05, adamw, wd 0.0005, cosine scheduler, stage `layer4`, seed 20261122.

ArcFace training loss 32.29769783020019; epoch time 31.282800599999973s; total 33.56s. Backbone changed 28/185 tensors; max abs delta 5.0218056e-05. Checkpoint 364.51 MiB SHA-256 `4340206adca8a4d00d9456af6d938c03972c242c59720e824488a5d1e9d214bf`. Đây chỉ là CPU pilot một epoch/5 bước, không phải full training.

Threshold được hiệu chỉnh riêng trên validation cho mỗi model, MAX Cosine, mỗi gallery được embedding từ chính model đó.

### Validation comparison

| Model | threshold val | known correct | open-set accuracy | FAR | FRR | mis-ID | unknown reject | no-decision | embed mean | match/probe | size | macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| buffalo_original | 0.369880 | 29/30 (96.67%) | 97.78% | 0.00% | 3.33% | 0.00% | 100.00% | 0.00% | 154.863 ms | 0.136 ms | 166.31 MiB | 97.72% |
| buffalo_finetuned | 0.346224 | 29/30 (96.67%) | 97.78% | 0.00% | 3.33% | 0.00% | 100.00% | 0.00% | 246.456 ms | 0.160 ms | 166.32 MiB | 97.72% |

### Test thăm dò (chạy sau lock, một lần)

| Model | threshold val | known correct | open-set accuracy | FAR | FRR | mis-ID | unknown reject | no-decision | embed mean | match/probe | size | macro F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| buffalo_original | 0.369880 | 28/30 (93.33%) | 95.56% | 0.00% | 6.67% | 0.00% | 100.00% | 0.00% | 282.747 ms | 0.350 ms | 166.31 MiB | 95.44% |
| buffalo_finetuned | 0.346224 | 28/30 (93.33%) | 95.56% | 0.00% | 6.67% | 0.00% | 100.00% | 0.00% | 365.461 ms | 0.287 ms | 166.32 MiB | 95.44% |

Test lock state `FROZEN_FOR_FINAL_TEST`. Test có 30 known +15 unknown cho mỗi model; threshold lấy từ validation, không dùng test để lựa chọn. Cả hai model cho cùng accuracy trong lần thăm dò này; không kết luận pilot tốt hơn. Cùng một synthetic source, không có session metadata, nên chưa phải đánh giá bên ngoài/production.

Kích thước trong bảng là ONNX dùng suy luận (model fine-tuned: 166.32 MiB); checkpoint PyTorch: 364.51 MiB. Latency validation đo Buffalo bằng onnxruntime_cpu và pilot bằng pytorch_cpu; vì backend khác nhau, không diễn giải chênh lệch này là benchmark cùng runtime. Test run đo hai model bằng onnxruntime_cpu với cùng phần cứng; vẫn chỉ là phép đo CPU thăm dò. Script baseline riêng ghi 801.083 ms/ảnh, trong khi comparison validation ghi 154.863 ms; đây là các lượt chạy khác nhau và cho thấy timing CPU dao động, nên không dùng làm benchmark hiệu năng ổn định.

Training plots: `results/charts/cpu_pilot/cpu_pilot_20261124_run01/`; comparisons: `results/comparisons/cpu_pilot/cpu_pilot_20261124_run01/`; checkpoint `checkpoints/cpu_pilot/cpu_pilot_20261124_run01/best.pt`; ONNX `models/finetuned/cpu_pilot/cpu_pilot_20261124_run01/iresnet50_arcface_cpu_pilot.onnx` (166.32 MiB; SHA `eca278cf66f3984e0da30643c7c8262905c276826273a220950f9c6a7f0af4e9`). ONNX export `ONNX_EXPORT_VERIFIED`; real-image parity `REAL_IMAGE_ONNX_PARITY_VERIFIED`, 6 crop, raw max abs 9.775161743164062e-06, normalized cosine min 0.9999998807907104.
