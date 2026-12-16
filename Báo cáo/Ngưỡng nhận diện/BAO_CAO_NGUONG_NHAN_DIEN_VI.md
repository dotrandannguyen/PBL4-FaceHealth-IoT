# Thực nghiệm ngưỡng nhận diện khuôn mặt Fine-tuned cho chấm công

**Trạng thái:** Test đánh giá sau khi khóa threshold trên Validation. Threshold mới chưa áp dụng vào ứng dụng.
**Ngày:** 16/12/2026

## Tóm tắt

- Model Fine-tuned FINAL; SHA-256 38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373; không huấn luyện lại.
- Ngưỡng hiện hành: 0.259192168713. Ngưỡng ứng viên được chọn: 0.387.
- Temporal gate giữ ở 0.60; gallery 5 embedding, MAX cosine, query 3 ảnh, chọn ảnh sắc nét nhất.
- Ngưỡng chống trùng enrollment 0.529791 không được áp dụng cho chấm công.
- Không sửa model_profiles, threshold, launcher, database hay mã vận hành.

## Kết quả lịch sử cần đối chiếu

- Ngưỡng Fine-tuned cũ 0,2591921687 đã được chọn từ validation. Báo cáo P1 cũ (đã xem trước đây) ghi FAR 42,965%, FRR 1,583%, nhận nhầm danh tính 2,771%, open-set accuracy 76,219% trên 3.537 known và 3.582 unknown probes.
- Kết quả cũ dùng gallery một ảnh/person và không mô phỏng temporal gate 3 khung; vì vậy chỉ là bối cảnh lịch sử, không so trực tiếp với Test hiện tại. Báo cáo hiện tại so ngưỡng cũ và mới trên cùng protocol 5 mẫu/3 khung.

## Dữ liệu và mô phỏng

- DigiFace-1M P1 tổng hợp. Source identity mới không giao với 200 identity trước đây; Validation và Test tách identity.
- Mỗi split có 40 known và 210 unknown identities theo protocol đã khóa. Known có 5 ảnh gallery và 3 query; unknown có tối đa hai truy vấn 3 ảnh.
- DigiFace P1 cung cấp crop mặt 112×112; chúng được giữ nguyên và đưa qua đúng chuẩn hóa ArcFace của ứng dụng. Protocol đo phần nhận diện sau căn chỉnh, không đo detector webcam.
- Mỗi bộ ba đi qua hàm production recognize_three_embeddings: ba cosine cặp đôi phải ≥0.60; sharpness tối thiểu 20; lấy khung sắc nét nhất; matcher production xác định người theo MAX cosine trên năm ảnh/person.
- Tập Test chỉ được suy luận sau khi threshold lock được tạo từ Validation; không dùng Test để chọn ngưỡng.

- SCRFD detection/quality từ camera và khác biệt ảnh synthetic so với camera thật không được đánh giá. Alignment thử nghiệm ban đầu gặp lỗi đọc đường dẫn Unicode; một lượt detector trên 500 crop chỉ cho 1 crop qua, nên không dùng kết quả đó làm thước đo detector.

## Test: so sánh ngưỡng cũ và mới

| Ngưỡng | Accuracy | Nhận đúng known | FAR (lượt) | FPIR (danh tính lạ) | FRR (qua gate) | FNIR | Nhận nhầm known | Chưa quyết định |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Cũ (0.259) | 29/460 (6.304%) | 7/40 (17.500%) | 55/420 (13.095%) | 52/210 (24.762%) | 0/7 (0.000%) | 33/40 (82.500%) | 0/40 (0.000%) | 376/460 |
| Ứng viên (0.387) | 83/460 (18.043%) | 7/40 (17.500%) | 1/420 (0.238%) | 1/210 (0.476%) | 0/7 (0.000%) | 33/40 (82.500%) | 0/40 (0.000%) | 376/460 |

## Validation: ngưỡng cũ và ứng viên đã khóa

| Ngưỡng | Known đúng | FAR lượt | FPIR danh tính lạ | Nhận nhầm known | Coverage | FNIR |
|---|---:|---:|---:|---:|---:|---:|
| Cũ (0.259) | 3/40 (7.500%) | 37/420 (8.810%) | 35/210 (16.667%) | 0/40 | 13.261% | 37/40 (92.500%) |
| Ứng viên (0.387) | 3/40 (7.500%) | 0/420 (0.000%) | 0/210 (0.000%) | 0/40 | 13.261% | 37/40 (92.500%) |

## Cổng chất lượng và nhất quán

Phiên không qua cổng được tính là không có quyết định (không tính đúng); bảng dưới tách rõ lỗi mờ và temporal để không che mất coverage.

- Validation Known: qua cổng 3/40; mờ 9; ba ảnh không nhất quán 28.
- Validation Unknown: qua cổng 58/420; mờ 96; ba ảnh không nhất quán 266.
- Test Known: qua cổng 7/40; mờ 7; ba ảnh không nhất quán 26.
- Test Unknown: qua cổng 77/420; mờ 85; ba ảnh không nhất quán 258.

## Quy tắc chọn

- Ứng viên Validation được chọn là threshold thấp nhất trên lưới 0.001 có 0 unknown identity cluster bị nhận nhầm. Đây chỉ là ứng viên định lượng; không khuyến nghị triển khai nếu coverage/nhận đúng known không đạt yêu cầu.
- Validation: FPIR identity 0.000%; cận trên exact một phía 95% 1.416%.
- Test độc lập, ứng viên: FPIR 1/210 = 0.476%; CI exact hai phía 95% 0.012%–2.624%; cận trên một phía 95% 2.239%.
- Với 210 unknown identity clusters và 0 false accept, cận trên một phía exact 95% xấp xỉ 1,42% trên benchmark tổng hợp; mẫu không đủ để chứng nhận FAR <1%.

## Định nghĩa

- FAR theo lượt = số unknown sessions nhận thành bất kỳ người nào / tổng unknown sessions.
- FPIR theo danh tính = unknown identities có ít nhất một lần được nhận thành người trong gallery / unknown identities; CI exact theo người.
- FRR = known được từ chối UNKNOWN / known sessions qua gate. FNIR = known sessions không nhận đúng, kể cả bị từ chối, nhận nhầm hoặc NO_DECISION.
- Accuracy tính known đúng và unknown bị từ chối đúng; NO_DECISION không tính đúng. Coverage báo riêng. Nhận nhầm danh tính là accepted nhưng sai employee.

## Kết luận

- Không đề xuất áp dụng ngưỡng 0.387: Test độc lập vẫn có 1/210 danh tính lạ được nhận nhầm, trong khi chỉ nhận đúng 7/40 known; 376/460 phiên không ra quyết định.
- Ứng viên giảm false accept so với ngưỡng cũ trên Test nhưng đánh đổi an toàn chưa đạt và tỷ lệ nhận đúng/coverage quá thấp. Giữ nguyên ngưỡng ứng dụng hiện tại cho đến khi có bộ kiểm thử chất lượng phù hợp; không coi ứng viên đã khóa là ngưỡng đạt chuẩn.

## Giới hạn

- Ảnh tĩnh không có video/time stamp: gate cosine ba ảnh được mô phỏng, nhưng chưa xác minh frame mới cách nhau 250ms hay hành vi camera liên tục.
- Kết quả synthetic-to-synthetic; không đánh giá camera webcam, người thật, ánh sáng, spoof/liveness hoặc hiệu năng trên nhân viên. Không tuyên bố AI đủ điều kiện ghi công.
- Nếu cần FAR dưới 1% có độ tin cậy, cần nhiều unknown identity clusters hơn và tập video/người thật có quyền sử dụng.

## Đầu ra

- threshold_sweep_validation.csv; validation_attempt_scores.csv; threshold_lock.json.
- test_metrics_old_vs_new.csv; test_attempt_scores.csv; test_predictions_old.csv; test_predictions_new.csv.
- test_confusion_matrix.png và các CSV; test_cosine_distributions.png; validation_threshold_sweep.png; test_open_set_roc.png; test_open_set_det.png.
- validation_embeddings.npz và test_embeddings.npz có SHA-256 kèm file JSON cache.
- confidence_intervals_exact.csv; validation_threshold_sweep_exact_ci.csv; recognition_gate_coverage.csv; test_roc_det_points.csv.
