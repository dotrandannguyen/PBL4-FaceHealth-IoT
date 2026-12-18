# AI2 thử nghiệm với ba ảnh chấm công

## Kết quả

Mô hình SVM được chọn qua validation theo người từ 10 cấu hình Random Forest, 10 Extra Trees và 10 SVM. Validation ưu tiên cân bằng Balanced Accuracy, Macro F1, Recall Fatigue và tỷ lệ báo nhầm. Không cấu hình nào đạt đồng thời Recall Fatigue từ 65% và tỷ lệ báo nhầm tối đa 10%. Mô hình lưu dùng ngưỡng 0,65 do validation chọn, với hai biên trùng nhau. Vì vậy tỷ lệ `Unknown` của SVM đến từ kiểm tra chất lượng ảnh. SVM không có biểu đồ độ quan trọng theo impurity của cây.

| Phiên bản | Đơn vị đánh giá và nhóm dữ liệu | Accuracy | Balanced Accuracy | Recall Fatigue | Báo nhầm Normal |
| --- | --- | ---: | ---: | ---: | ---: |
| RF đặc trưng chớp mắt | 775 cửa sổ gồm 30 lần chớp, fold 1 UTA-RLDD | 80,26% | 85,50% | — | — |
| RF 12 giây | 148 cửa sổ, 5 người UTA-RLDD | 81,08% | 81,10% | 80,00% | 17,81% |
| Model 30 giây | 54 cửa sổ, nhóm UTA-RLDD giữ riêng ở lần trước | 68,52% | 69,51% | 42,86% | 3,85% |
| Extra Trees ba ảnh trước ngưỡng | 240 bộ ba, 5 người UTA-RLDD đã dùng đánh giá | 57,50% | 57,50% | 60,00% | 40,83% |
| Extra Trees ba ảnh sau ngưỡng | Cùng 240 bộ ba | 45,42% | 45,42% | 1,67% | 2,50% |
| SVM ba ảnh, train | 1.440 bộ ba, 30 người, đánh giá ngay trên tập fit | 80,90% | 80,90% | — | — |
| SVM ba ảnh, validation | 1.440 bộ ba, 30 người, 3 fold theo người | 59,10% | 59,10% | 51,53% | 26,11% |
| SVM ba ảnh, nhóm test lịch sử | Cùng 240 bộ ba của 5 người, nhóm chỉ dùng đánh giá trong lần train này | 47,92% | 47,92% | 40,00% | 40,00% |
| Quy trình chọn và train ba ảnh, nested CV | 1.680 bộ ba, 35 người, 4 fold ngoài và 3 fold trong | 51,07% | 51,07% | 53,93% | 45,00% |

Ở nhóm lịch sử, SVM trả nhãn cho 87,92% mẫu và đo được Accuracy 54,50% trên các mẫu đó. Khi tính cả 29 mẫu `Unknown` trong mẫu số, Accuracy là 47,92% và Macro F1 là 50,73%. Ma trận nhầm lần lượt theo cột Normal, Fatigue, Unknown là `[67, 48, 5]` cho nhãn Normal và `[48, 48, 24]` cho nhãn Fatigue. Nested CV cho Macro F1 52,86% và tỷ lệ Chưa đánh giá 6,90%. Các cửa sổ dài có dữ liệu và đơn vị đánh giá khác, nên bảng chỉ đối chiếu trực tiếp ba hàng chạy trên cùng 240 bộ ba.

Khoảng cách giữa train, validation và nhóm giữ riêng cho thấy model học được tín hiệu ít ổn định giữa người. CSV có 1.564/1.680 bộ ba qua kiểm tra chất lượng. 50 mẫu bị mờ, 36 mẫu có khuôn mặt không dùng được và 30 mẫu có góc quá lớn. Bộ lọc offline loại 59/840 mẫu Fatigue và 57/840 mẫu Normal trên toàn bộ CSV. Riêng nhóm lịch sử, bộ lọc loại 24/120 mẫu Fatigue và 5/120 mẫu Normal. Kiểm tra trùng khớp tuyệt đối trên vector đặc trưng không tìm thấy vector trùng giữa hai người. Mã người và thông tin nguồn chỉ dùng để chia nhóm, kiểm tra dữ liệu và truy vết. Trong UTA-RLDD, người tham gia cung cấp nhãn ở cấp video. Một bộ ba kéo dài khoảng nửa giây trong video Drowsy có thể không chứa biểu hiện quan sát được. Đánh giá này chưa xác lập chất lượng với mệt mỏi khi làm việc hoặc với ảnh ESP32-CAM.

## Mã nguồn và cách chạy

Từ thư mục `pbl4-face-ai`, chạy quy trình bằng PowerShell. Môi trường CPU đã có tại `../.pbl4-run/ai2-temporal/venv`.

```powershell
powershell -NoProfile -File scripts/Run-AI2Retrain.ps1 -BudgetMinutes 240 -Jobs 4
powershell -NoProfile -File scripts/Run-AI2Retrain.ps1 -BudgetMinutes 30 -Jobs 4 -SkipDrozy
```

Script sao lưu theo tên phiên bản trong `retrain-preserved`, dùng lại CSV ba ảnh và thử nghiệm đã lưu, rồi xuất kết quả dưới `../.pbl4-run/ai2-temporal/triplet-retrain`. Thư mục có `features.csv`, `model.joblib`, `metrics.json`, `confusion_matrix.png` và `replay.json`. `search-v1` giữ checkpoint của từng cấu hình và fold. DROZY giữ checkpoint theo phiên và theo mã SHA-256 của model. Khi kho đã tải trọn gói, lần chạy kế tiếp dùng lại ZIP. Nếu máy chủ ngắt giữa lúc tải và không hỗ trợ Range, cần tải lại phần ZIP dở dang. Thời hạn được kiểm tra giữa cấu hình hoặc phiên xử lý, nên thao tác đang chạy có thể kết thúc sau mốc đã chọn.

Demo độc lập nhận ba JPEG có sẵn theo thứ tự thời gian hoặc lấy ba ảnh từ video local.

```powershell
$py = '../.pbl4-run/ai2-temporal/venv/Scripts/python.exe'
$model = '../.pbl4-run/ai2-temporal/triplet-retrain/model.joblib'
& $py -B -m src.ai2_triplet_infer --model $model first.jpg second.jpg third.jpg
& $py -B -m src.ai2_triplet_infer --model $model --video ../.pbl4-run/ai2-temporal/videos/F2_15/0.mp4 --start-seconds 60
& $py -B -m src.ai2_replay --model $model
```

`src/ai2_triplet.py` quy định thứ tự 75 đặc trưng, Face Mesh từng ảnh, tỷ lệ hình học mắt và miệng, pitch/yaw/roll, độ bất đối xứng và biến động qua ba ảnh. Bộ lọc kiểm tra một mặt, kích thước tối thiểu, ánh sáng, độ nét và góc. Ảnh rộng hơn 640 px được thu về 640 px và giữ tỷ lệ. Các ảnh offline cách nhau khoảng 0,25 giây theo FPS nguồn. Bộ lọc offline xấp xỉ điều kiện đầu vào của AI1. Chưa đo thực nghiệm mức lọc của AI1 đối với biểu hiện mệt mỏi hay khoảng cách timestamp thật của ESP32-CAM.

CPU xử lý ba ảnh đã giải mã trong 29,28 ms trung vị, p95 34,35 ms, đo trên 8 lượt. Với ba JPEG gửi dưới dạng JSON/base64, đo cả giải mã, xử lý và tạo JSON trả về mất 134,97 ms trung vị, p95 151,02 ms, chưa gồm IPC và thời gian lấy ảnh. Đọc và seek MP4 rồi trích xuất và suy luận mất 243,47 ms trung vị. Replay có 20 bộ ba RGB từ các video nhãn Normal/Drowsy và 7 lỗi mô phỏng gồm ảnh thiếu, ảnh hỏng, mất mặt, mờ, tối, quá sáng và hai mặt. Cả 7 lỗi trả `Unknown`. Kiểm thử trực tiếp với kính, thay đổi góc và ánh sáng thật, người mệt thật và thiết bị chấm công vẫn cần mẫu hợp lệ tại chỗ.

Nếu một phiên bản sau đạt yêu cầu kiểm thử, phương án tích hợp là chuyển bản sao ba ảnh AI1 đã lấy sang worker ngoài luồng chấm công, dùng `--stdio` qua IPC cục bộ hoặc pipeline tương đương. AI1 tiếp tục xác nhận danh tính và ghi công độc lập. AI2 trả thông tin thử nghiệm riêng theo mã lượt. Dùng đúng ba ảnh theo timestamp thay vì bộ `start, best, end` nếu `best` có thể trùng hai ảnh kia. Kết quả lần này giữ ở chế độ độc lập.

## Nguồn dữ liệu đã khảo sát

| Nguồn | Quy mô, nhãn và kiểu camera | Truy cập và khả năng dùng |
| --- | --- | --- |
| [UTA-RLDD](https://sites.google.com/view/utarldd/home) | 60 người, 180 video webcam với các nhãn Alert, Low Vigilance, Drowsy. Bản đầy đủ khoảng 111 GB. | Dùng lại checkpoint RGB của 35 người, bỏ Low Vigilance. Nhãn tự báo cáo theo video, chỉ dùng làm nhãn thay thế cho thử nghiệm. Theo điều khoản nguồn UTA-RLDD. |
| [DROZY](https://www.drozy.ulg.ac.be/) | 14 người, tối đa 3 phiên mỗi người, 36 phiên video sau các trường hợp thiếu hoặc hủy. Video Kinect hồng ngoại. KSS và bài đo phản ứng PVT. Gói ORBi khoảng 2,46 GB. | Pilot Face Mesh đạt 3/4 bộ ba, tải duy nhất bộ bổ sung này. Đối chiếu ở cấp phiên, tách khỏi quá trình huấn luyện và chọn ngưỡng. Giữ video và dữ liệu dẫn xuất trong phạm vi nghiên cứu nội bộ. [Kho ORBi](https://orbi.uliege.be/handle/2268/191620) · [Điều khoản DROZY](https://orbi.uliege.be/bitstream/2268/191620/5/DROZY-LicenseAgreement-20180718.pdf) |
| [NTHU Drowsy Driver](https://cv.cs.nthu.edu.tw/php/callforpaper/datasets/DDD/) | 36 người, video tình huống lái xe mô phỏng với kính/ánh sáng khác nhau, biểu hiện theo kịch bản. | Cổng tác giả không truy cập được khi kiểm tra. Bản mirror đã xem khoảng 0,82 GB, điều khoản chưa xác minh. Không tải. |
| [YawDD](https://www.discover.uottawa.ca/index.php/dataset-and-software/76-dataset) | Video lái xe có ngáp, nói và im lặng. Bản TAR công khai khoảng 5,31 GB. | Dữ liệu hỗ trợ nhận ra ngáp, thiếu nhãn fatigue độc lập và chưa xác minh được điều khoản từ bản mirror. Không tải. [Mirror](https://traces.cs.umass.edu/docs/traces/multimedia/) |
| [MRL Eye Dataset](https://mrl.cs.vsb.cz/eyedataset.html) | 84.898 ảnh hồng ngoại vùng mắt từ 37 người, mở/nhắm mắt cùng thông tin điều kiện chụp. | Tác giả cung cấp cho nghiên cứu. Thiếu ảnh toàn mặt và bộ ba đồng bộ, nên không dùng huấn luyện nhãn trạng thái. |
| [OperatorEYEVP](https://www.mdpi.com/1424-8220/23/13/6197) và [HFAVD](https://www.mdpi.com/2076-3417/14/22/10510) | Video RGB kịch bản làm việc, 10 người trong bộ OperatorEYEVP. Có đánh giá chủ quan và bài đo nhận thức phù hợp hơn với đề tài. | Đường tải mà tác giả công bố trả lỗi lúc khảo sát. Chưa xác minh dung lượng thực tải và điều khoản của hiện vật. |
| [FatigueView](https://github.com/FatigueView/fatigueview/tree/main/dataset), [DMD](https://dmd.vicomtech.org/) và [LFD](https://github.com/zykev/facial_fatigue) | FatigueView công bố thư mục nhãn ngáp trên 20 video ẩn danh. DMD có video đa cảm biến. LFD hướng đến mệt mỏi nhận thức. | FatigueView chỉ dùng làm tín hiệu phụ nếu có dữ liệu hợp lệ. DMD có điều khoản học thuật và quyền tải bị giới hạn. Chưa xác minh quyền truy cập dữ liệu LFD. Không tải. |

Tham chiếu DROZY dùng KSS ≤4 và tỷ lệ phản ứng ≥500 ms tối đa 5% cho Normal. Tham chiếu Fatigue dùng KSS ≥7 và tỷ lệ phản ứng ≥500 ms từ 10%. Mỗi phiên cần ít nhất 30 phản ứng hợp lệ. Đây là quy tắc đối chiếu thực nghiệm ở hai đầu dải, được đặt trước khi xem dự đoán, không phải nhãn gốc của từng bộ ba. Model biểu quyết riêng theo phiên trên 12 bộ ba, cần ít nhất 7 bộ ba cùng nhãn. Phiên có tham chiếu hợp lệ nhưng không đủ phiếu được giữ trong mẫu số với `Unknown`. [Tài liệu PVT](https://pmc.ncbi.nlm.nih.gov/articles/PMC8240655/)

Trong 36 phiên có video, 18 phiên của 13 người đạt tiêu chí đối chiếu, gồm 7 Normal và 11 Fatigue. Kết quả hồng ngoại là 1 phiên đúng và 17 phiên `Unknown`, tương đương Accuracy 5,56% khi tính cả phiên không có kết quả. Bộ lọc loại 172/216 bộ ba ở 18 phiên này, chủ yếu do ảnh mờ (91 bộ ba) và mặt không dùng được (78 bộ ba). Kết quả cho thấy pipeline RGB hiện tại có độ phủ rất thấp khi chuyển sang camera NIR. Báo cáo lưu ở `drozy/external_metrics.json`, với các chỉ số chỉ áp dụng ở cấp phiên hồng ngoại.
