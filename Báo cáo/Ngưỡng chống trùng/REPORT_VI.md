# Thực nghiệm ngưỡng chống đăng ký trùng khuôn mặt

**Kết quả:** Hoàn tất thực nghiệm định lượng; ngưỡng ứng viên **0.529791441724** được chọn và khóa trên Validation, sau đó đánh giá Test. **Chưa áp dụng ngưỡng vào ứng dụng.**

## Model và phương pháp
- Model Fine-tuned FINAL hiện tại; SHA-256: 38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373; kích thước 174,400,051 bytes; ONNX Runtime CPU; đầu ra 512D.
- Tiền xử lý: ảnh căn chỉnh 112×112 BGR; OpenCV scale 1/127.5, trừ mean 127.5, đổi BGR→RGB; embedding L2-normalize.
- Mỗi nhân viên gallery có đúng 5 embedding. Mỗi lần thử có 5 embedding mới. Với từng người trong gallery, tính cosine toàn bộ 5×5 rồi lấy MAX; chọn gallery có điểm cao nhất. Báo trùng nếu best score ≥ ngưỡng, khớp FaceDuplicateChecker.
- Mỗi split có 25 người trong gallery và 25 danh tính ứng viên mới. 12 lần thử không trùng crop/người; 300 lượt trùng và 300 lượt người mới mỗi split.
- Chọn ngưỡng duy nhất trên Validation bằng **max Youden J = TPR − FAR**; đồng hạng ưu tiên FAR thấp. Khóa tại threshold_lock.json trước khi trích xuất/chấm điểm Test. Không dùng Test chọn ngưỡng.
- Validation/Test: 50/50 danh tính tách biệt, giao = 0; ảnh được chọn giao = 0. Model hash và manifest hash được kiểm tra trước chạy.
- Model không huấn luyện lại; không sửa cấu hình/ngưỡng ứng dụng.

## Giới hạn dữ liệu
Nguồn là DigiFace-1M P1 tổng hợp, manifest 7,169 ảnh thuộc 100 danh tính. Dataset không gắn nhãn năm tư thế enrollment nên phép thử mô phỏng đúng 5 vector và phép so khớp 5×5, nhưng không kiểm tra được năm góc chụp thực tế hay chất lượng camera. Pool P1 từng xuất hiện trong báo cáo nhận diện khám phá trước đây; Test lần này tách danh tính khỏi Validation nhưng không phải blind test mới hoàn toàn. Vì vậy các kết quả chỉ là **ứng viên nghiên cứu**, không chứng minh tỷ lệ lỗi trên nhân viên thật.

## Phân bố score MAX 5×5
| Split | Cùng người n / mean / median / P05 / P95 | Khác người n / mean / median / P95 / P99 |
|---|---|---|
| Validation | 300 / 0.7245 / 0.7268 / 0.6183 / 0.8238 | 14700 / 0.1585 / 0.1528 / 0.2961 / 0.3598 |
| Test | 300 / 0.7210 / 0.7206 / 0.6253 / 0.8168 | 14700 / 0.1599 / 0.1543 / 0.2912 / 0.3531 |

## Kết quả tại ngưỡng khóa 0.52979144
| Split | Phát hiện trùng | Bỏ sót (FRR) | Báo trùng nhầm (FAR) | Đúng quyết định | Cảnh báo nhầm người | AUC |
|---|---|---|---|---|---:|---:|
| Validation | 300/300 (100.00%) | 0/300 (0.00%) | 0/300 (0.00%) | 600/600 (100.00%) | 0 | 1.0000 |
| Test (khóa trước) | 299/300 (99.67%) | 1/300 (0.33%) | 0/300 (0.00%) | 599/600 (99.83%) | 0 | 1.0000 |

Test Wilson 95% theo lượt: TPR [98.14%, 99.94%], FAR [0.00%, 1.26%]. Bootstrap 95% gom cụm theo danh tính: TPR [99.00%, 100.00%], FAR [0.00%, 0.00%]. Số danh tính có ít nhất một lỗi trong 12 lượt: bỏ sót 1/25, báo nhầm 0/25; khoảng nhị thức chính xác theo người ở operating_point_validation_test.csv. Wilson theo lượt có thể lạc quan do các ảnh tổng hợp cùng danh tính phụ thuộc nhau.

## Tệp kết quả
- cosine_score_distributions.png — phân bố cùng/khác người.
- far_frr_by_threshold.png — FAR/FRR theo threshold.
- roc_validation_and_test.png — ROC; ngưỡng chỉ chọn trên Validation.
- confusion_matrix_test.png và confusion_matrix_test.csv — Test.
- threshold_sweep_validation.csv — sweep Validation 0.001.
- selected_threshold_validation_metrics.csv, operating_point_validation_test.csv.
- registration_trials_validation.csv, registration_trials_test.csv, pairwise_max_5x5_scores.csv.
- protocol_lock.json, threshold_lock.json, experiment_metadata.json, run_experiment.py.

## Quyết định áp dụng
Ngưỡng 0.529791441724 chỉ là ứng viên được chọn theo Validation trên dữ liệu tổng hợp. Không ghi vào FaceDuplicateChecker, .env, model_profiles.json hay database. Trước khi triển khai cần thử trên tập mới hoàn toàn gồm nhiều phiên enrollment thật có quyền sử dụng, chia theo danh tính trước khi xem số liệu, và chốt mức FAR chấp nhận. Không thay threshold nhận diện chấm công.
