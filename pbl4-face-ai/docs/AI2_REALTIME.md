# AI2 webcam độc lập

## Nâng cấp và đánh giá theo người

Từ thư mục gốc repo, chạy một lệnh để dùng bản sao lưu 81,08%, tải các clip còn thiếu, lưu đặc trưng từng khung hình và train model thử nghiệm trên CPU.

```powershell
Set-Location pbl4-face-ai
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_upgrade --workers 4
```

Chạy lại cùng lệnh khi bị gián đoạn. Chương trình giữ video đã có, ghi checkpoint sau mỗi clip và giữ kết quả tìm tham số sau mỗi cấu hình thời lượng. CSV cũ chỉ chứa số liệu đã tổng hợp, nên các video đã có cần chạy Face Mesh một lần để tạo bộ đệm theo khung hình cho các cửa sổ 12, 20 và 30 giây. Cả ba dùng chung bộ đệm 12 FPS.

Kết quả và model ứng viên nằm trong `.pbl4-run/ai2-temporal/upgrade/`. Tập test mới và tập test cũ đều được giữ ngoài quá trình chọn cửa sổ và tham số. Bản sao lưu nằm ở `.pbl4-run/ai2-temporal/backup-81.08/`.

Mở webcam với model ứng viên sau khi huấn luyện xong.

```powershell
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_webcam --model ../.pbl4-run/ai2-temporal/upgrade/model.joblib
```

Launcher mặc định tiếp tục dùng model 81,08%. Model ứng viên lấy trung bình xác suất của tối đa ba lần dự đoán gần nhất và xóa lịch sử khi mất mặt hoặc cửa sổ thiếu dữ liệu. Các số trong báo cáo đánh giá được tính theo từng cửa sổ độc lập.

AI2 dùng MediaPipe Face Mesh trên CPU và Random Forest 200 cây để phân loại **Bình thường** và **Mệt mỏi có biểu hiện buồn ngủ**. Mỗi lần phân tích dùng 12 giây ở 12 mẫu/giây. Sau cửa sổ đầu tiên, giao diện cập nhật mỗi giây và hiện **Chưa đánh giá** khi thiếu mặt hoặc dưới 80% mẫu hợp lệ.

## Mở webcam

Nhấp đúp `pbl4-face-ai/AI2_WEBCAM.cmd` hoặc chạy PowerShell từ thư mục gốc repo.

```powershell
$repo = (Get-Location).Path
$python = Join-Path $repo '.pbl4-run/ai2-temporal/venv/Scripts/python.exe'
Push-Location pbl4-face-ai
& $python -B -m src.ai2_webcam --camera 0
Pop-Location
```

Giữ mặt hướng về camera đến khi đầy thanh tiến độ. Q hoặc ESC đóng cửa sổ. Có thể thêm `--video <đường-dẫn>` để kiểm tra bằng một clip local. Thêm `--headless --seconds 20` để kiểm tra và xem log mà không mở cửa sổ. Chương trình đọc webcam trong RAM.

## Chuẩn bị môi trường CPU

Từ thư mục gốc repo, dùng Python 3.11 trên Windows.

```powershell
py -3.11 -m venv .pbl4-run/ai2-temporal/venv
$python = Join-Path (Get-Location).Path '.pbl4-run/ai2-temporal/venv/Scripts/python.exe'
& $python -m pip install numpy==1.26.4 opencv-contrib-python==4.11.0.86 mediapipe==0.10.21 scikit-learn==1.7.2 joblib==1.5.2 scipy==1.16.2 jax==0.4.38 jaxlib==0.4.38
```

## Tải tập con UTA-RLDD

Script đọc danh mục ZIP của tác giả bằng HTTP Range và chỉ tải các video đã chọn từ bản sao Kaggle. Kích thước và CRC của từng video được kiểm tra với danh mục ZIP gốc. Tham số ngân sách tính trên tổng kích thước các clip cần tải. [Nguồn UTA-RLDD và bài báo](https://sites.google.com/view/utarldd/home) · [Bản sao video](https://www.kaggle.com/datasets/thuannn18022005/uta-rldd-full)

```powershell
py -B pbl4-face-ai/scripts/download_utarldd_subset.py --archives 1 2 3 4 7 8 --list
py -B pbl4-face-ai/scripts/download_utarldd_subset.py --archives 1 2 3 4 7 8 --subjects F4_45 F2_17 F1_04 --budget-mib 260
py -B pbl4-face-ai/scripts/download_utarldd_subset.py --archives 3 4 5 6 7 8 --subjects F2_16 F2_20 F2_24 F3_27 F3_31 F4_44 --budget-mib 2500
py -B pbl4-face-ai/scripts/download_utarldd_subset.py --archives 2 3 4 5 6 9 --subjects F1_10 F2_18 F2_21 F3_34 F3_35 F5_51 --budget-mib 4400
```

Với dữ liệu đã tải sẵn, đặt dưới `.pbl4-run/ai2-temporal/videos/<subject_id>/`. Tên `0.mp4` hoặc `Alert.mp4` nhận nhãn `Normal`. Tên `10.mp4` hoặc `Drowsy.mp4` nhận nhãn `Fatigue`. Cũng nhận MOV, M4V và AVI. Mã `subject_id` phải ổn định giữa hai lớp và tất cả các lần thu.

## Trích đặc trưng và train

Để tải các video còn thiếu, trích đặc trưng, train và đánh giá trong một lệnh, dùng quy trình tự động sau. Chạy lại chính lệnh này để tiếp tục khi bị gián đoạn. Sau khi dữ liệu và model đã hoàn tất, script dùng lại checkpoint và model đã lưu.

```powershell
Push-Location pbl4-face-ai
& ../.pbl4-run/ai2-temporal/venv/Scripts/python.exe -B -m src.ai2_run
Pop-Location
```

Có thể chạy từng bước riêng từ thư mục gốc repo.

```powershell
$python = Join-Path (Get-Location).Path '.pbl4-run/ai2-temporal/venv/Scripts/python.exe'
Push-Location pbl4-face-ai
& $python -B -m src.ai2_temporal_training extract --seconds 12 --fps 12 --start-seconds 60 --max-seconds 180 --workers 3
& $python -B -m src.ai2_temporal_training train --test-subjects F1_04 F1_10 F3_31 F4_44 F5_51
Pop-Location
```

CSV chứa mã người, nhãn, video, mốc thời gian, tỷ lệ mẫu hợp lệ và 15 đặc trưng. EAR và MAR được tổng hợp theo cửa sổ, cùng thời lượng và tần suất chớp mắt, độ dài nhắm mắt, các thống kê góc cúi/ngửa và PERCLOS ước lượng từ ngưỡng EAR. Các cửa sổ đã dùng để train không chồng nhau. Webcam dùng cùng phép trích đặc trưng, với bước cập nhật 1 giây.

Mỗi đoạn tối đa 5 cửa sổ được lưu vào `progress.sqlite3`. Nếu dừng giữa đoạn, chạy lại đúng lệnh để dùng lại các đoạn đã lưu và xử lý lại đoạn đang dở. CSV hoàn chỉnh được ghi vào `features.csv` khi lệnh hoàn tất. Các file này nằm trong `.pbl4-run/ai2-temporal/`.

Train tạo `model.joblib` và `metrics.json`. Tùy chọn `--tune` chọn tham số theo các fold chỉ gồm người trong tập train. Báo cáo có Accuracy, Balanced Accuracy, Precision, Recall, F1, ma trận nhầm lẫn và danh sách người ở hai tập. Hàng trong ma trận là nhãn thật và cột là nhãn dự đoán, theo thứ tự **Bình thường, Mệt mỏi**. Kết quả đo trên các cửa sổ video của tập con UTA-RLDD.
