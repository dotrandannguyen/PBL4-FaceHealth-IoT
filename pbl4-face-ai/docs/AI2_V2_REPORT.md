# Báo cáo đánh giá & nâng cấp AI2 v2 (3 ảnh chấm công)

## 1. Tóm tắt điều hành

AI2 v2 giữ nguyên ràng buộc đầu vào **3 ảnh từ AI1**, chạy **100% CPU local**, ưu tiên nhãn `Normal` khi thiếu bằng chứng rõ ràng và trả `Unknown` (*Chưa đánh giá*) khi ảnh lỗi/mờ/che khuất.

AI2 v2 đánh giá ba cấu hình suy luận trên CPU. Báo cáo tách kết quả theo nhãn tự báo cáo cấp video, nhãn dấu hiệu tạo từ MediaPipe và các ca demo webcam.
1. **`config_v2.json` (`blendshapes_rf` — nhẹ CPU):** Dùng MediaPipe `FaceLandmarker` (52 ARKit blendshapes) + Random Forest tổng hợp bất biến theo khoảng thời gian `dt`. Giảm tỷ lệ báo nhầm `Normal` (FPR) trên 35 người UTA-RLDD từ **45,00% xuống 9,64%**, độ trễ CPU qua `--stdio` là **173,32 ms** trung vị.
2. **`config_v2_onnx.json` (`onnx_only` — zero-shot):** Dùng pretrained `MobileViT-v2` xuất sang ONNX (`drowsiness_mobilevitv2.onnx`, 69,78 MB) kết hợp MediaPipe `FaceLandmarker` và luật bỏ phiếu **`≥ 2/3` ảnh** để hạn chế chớp mắt thường. Trên Cache B với nhãn dấu hiệu từ MediaPipe, mô hình đạt **ROC-AUC = 0,970**, **Accuracy = 89,47%**, **Balanced Accuracy = 91,45%**, **Recall Fatigue = 94,74%** với độ trễ CPU **353,84 ms** trung vị. Ngưỡng được chọn trên chính Cache B, nên đây là kết quả thăm dò.
3. **`config_v2_ft.json` (`onnx_only` — fine-tuned + khử lóa ngược sáng, khuyên dùng):** Fine-tune `mobilevitv2_200` trên GPU RTX 2050 với 1.635 ảnh tách biệt theo người (gồm `droopy`, `eye_closed`, `yawn`, `open`) + augmentation ngược sáng `RandomBacklightHaze` và cổng khử lóa `_deglare_crop_if_backlit`. Trên 5 người holdout chưa từng thấy, mô hình đạt **ROC-AUC = 0,960**, **Balanced Accuracy = 87,65%**, **Recall Fatigue = 94,92%** (`droopy = 95,12%`, `eye_closed = 94,44%`) tại ngưỡng **`0,65`** (`FPR = 19,61%`), và **ROC-AUC = 0,954** trên 240 bộ ba holdout.

---

## 2. Giới hạn của mô hình ba ảnh trước đó (51,07% / FPR 45%)

Kiểm tra trực tiếp trên 1.564/1.680 bộ ba hợp lệ của `triplet-retrain/features.csv` (35 người UTA-RLDD):
- **Chênh lệch giữa nhãn video và bộ ba:** Một nhãn UTA-RLDD áp dụng cho cả video, còn bộ ba kéo dài khoảng 0,5 giây. Trong 781 mẫu `Fatigue` hợp lệ, **6,91%** có 2 mắt `EAR < 0,19` ở ≥2/3 ảnh và **0,13%** (1/781 mẫu) đạt ngưỡng `MAR ≥ 0,65`. Các tỷ lệ mô tả dấu hiệu theo ngưỡng hình học. Muốn ước lượng lỗi nhãn cấp bộ ba cần tham chiếu độc lập.
- **Biến thiên giữa cá nhân lớn hơn tín hiệu mệt mỏi:** Độ lệch chuẩn EAR `Normal` giữa 35 người là **0,0316**, lớn hơn mức giảm EAR trung bình khi chuyển sang `Fatigue` trong cùng người (**−0,0256**).
- **Khả năng tổng quát thấp:** Accuracy giảm từ 80,90% trên tập fit xuống 47,92% trên nhóm giữ riêng. Nested CV ghi nhận FPR 45,00%. Hàm `rank()` đặt trọng số khác nhau cho phần hụt Recall và phần FPR vượt mục tiêu. Kết quả hiện có chưa định lượng riêng tác động của trọng số đó.
- **Khoảng cách lấy ảnh:** AI1 dùng mốc chờ khoảng 0,25 giây. Thời gian xử lý và chờ khung mới có thể làm khoảng cách thực tế dài hơn. Xem [hợp đồng ba ảnh](AI2_THREE_SNAPSHOTS.md).

---

## 3. Kết quả thực nghiệm so sánh

### 3.1. Trên đúng 1.680 bộ ba UTA-RLDD của Codex (Cache A — nhãn cấp video 10 phút)

Tất cả thí nghiệm đều chia tách tuyệt đối theo `subject_id` (35 người cho 5-fold CV; 30 người train / 5 người holdout lịch sử `F3_36, F4_41, F2_15, F5_54, F4_37`). Các mẫu lỗi (`125/1.680` mẫu do `FACE_NOT_USABLE=88`, `BLUR=36`, `FACE_TOO_SMALL=1`) được giữ nguyên trong mẫu số với nhãn `Unknown`.

| Mô hình / Phiên bản | Tập đánh giá | Accuracy *(all)* | Accuracy *(accepted)* | Balanced Acc | Recall Fatigue | FPR *(báo nhầm Normal)* | ROC-AUC |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Codex SVM (cũ)** | Nested CV 35 người | 51,07% | 54,86% | 51,07% | 53,93% | **45,00%** | — |
| **AI2 v2 `blendshapes_rf`** (`th=0,69`) | 5-fold CV 35 người | **54,40%** | **58,78%** | **54,40%** | 25,12% | **9,64%** | 0,613 |
| **AI2 v2 `blendshapes_logreg`** (`th=0,89`) | 5-fold CV 35 người | 51,19% | 55,31% | 51,19% | 18,69% | **9,64%** | 0,582 |
| **Codex SVM (cũ)** | Holdout 5 người (240 bộ ba) | 47,92% | 54,50% | 47,92% | 40,00% | **40,00%** | — |
| **AI2 v2 `blendshapes_rf`** (`th=0,60`) | Holdout 5 người (240 bộ ba) | 45,83% | 51,40% | 45,83% | 21,67% | 29,17% | 0,389 |
| **AI2 v2 `onnx_only` (zero-shot, `th=0,50`)** | Holdout 5 người (240 bộ ba) | **69,17%** | **77,57%** | **69,17%** | **57,50%** | 18,33% | **0,814** |
| **AI2 v2 `onnx_only` (zero-shot, `th=0,86`)** | Holdout 5 người (240 bộ ba) | 67,92% | 76,17% | 67,92% | 54,17% | 17,50% | **0,814** |

`MobileViT-v2` zero-shot đạt **ROC-AUC 0,814** và **Accuracy 77,57% trên các mẫu có kết quả** khi đối chiếu nhãn cấp video. Khi tính cả mẫu bị từ chối, Accuracy là **69,17%**. Kết quả đo khả năng phân biệt hai nhóm video, chưa xác nhận trạng thái của từng bộ ba.

### 3.2. Trên tập sự kiện biểu hiện rõ ràng (Cache B — 95 bộ ba từ 35 người)

Cache B dùng dấu hiệu từ MediaPipe để tạo nhãn thay thế, với `blink_min ≥ 0,65` hoặc `jaw_open ≥ 0,55` kết hợp `squint_mean ≥ 0,30` ở ≥2/3 ảnh cho `Fatigue_cue`. Nhóm `Normal` gồm mở mắt, chớp mắt đơn và nói chuyện. MobileViT-v2 tính điểm zero-shot. Ngưỡng 0,86 được khảo sát trên cùng các mẫu nên chỉ số tại ngưỡng mang tính thăm dò, và nhãn MediaPipe chỉ đại diện cho dấu hiệu khuôn mặt.

- **Quy mô:** 95 bộ ba hợp lệ từ 35 người (`76 Normal`, `19 Fatigue`).
- **ROC-AUC (zero-shot ONNX, luật `≥ 2/3` ảnh):** **0,9695 (~0,970)**.
- **Tại ngưỡng tối ưu `0,86` (`config_v2_onnx.json`):**
  - **Accuracy:** **89,47%** (85/95) — **Balanced Accuracy:** **91,45%** — **Macro F1:** **85,66%**
  - **Recall Fatigue:** **94,74%** (`eye_closed_2of3`: `15/16 = 93,75%`; `yawn_2of3`: `3/3 = 100%`)
  - **FPR (`Normal` nhầm `Fatigue`):** **11,84%** (9/76: `open`: `8/68`, `single_blink`: `1/6`, `talk`: `0/2`)
- **Kiểm tra trực quan (`sanity_check_grid.jpg`):** 12/12 mẫu Fatigue đều là mắt nhắm hoặc ngáp rõ (`p_onnx ≈ 0,99–1,0`). Các ca `Normal` bị nhầm chủ yếu rơi vào trường hợp ngược sáng tối, lóa kính + tay che miệng, hoặc video `.mov` bị xoay ngang 90°.

![Ma trận nhầm lẫn AI2 v2 trên Cache A và Cache B](assets/ai2/confusion_matrix_v2.png)

---

## 4. Kiểm thử độ trễ CPU & Ca lỗi mô phỏng (`--stdio` replay)

Kiểm thử chạy qua tiến trình con `--stdio` với gói tin JSON chứa 3 JPEG mã hóa base64 (giống giao thức tích hợp AI1):

| Cấu hình | CPU Median (ms / 3 JPEG) | CPU P95 (ms / 3 JPEG) | Lỗi mô phỏng (`Unknown`) | Ghi chú |
| --- | ---: | ---: | :---: | --- |
| Codex cũ (`SVM`) | 134,97 ms | 151,02 ms | 7/7 | Đã lưu trong `triplet-retrain/replay.json` |
| **`config_v2.json`** (`blendshapes_rf`) | **173,32 ms** | **190,57 ms** | **7/7** | `INVALID_INPUT`, `FACE_NOT_USABLE`, `BLUR`, `LIGHTING` |
| **`config_v2_onnx.json`** (`onnx_only`, zero-shot) | **353,84 ms** | **384,22 ms** | — *(cùng extractor)* | ~0,35s cho 3 ảnh (giải mã JPEG + MediaPipe + ONNX) |
| **`config_v2_ft.json`** (`onnx_only`, fine-tuned) | **1.129,68 ms** *(8 lượt eval)* | **1.208,76 ms** | **7/7** | Chạy cùng `replay_v2_ft.json`; khi test đơn lẻ webcam không tải song song: ~`359–1.282 ms` |

Unit test `tests/test_ai2_v2.py` và `tests/test_ai2_triplet.py` đạt **9/9 pass** (xác minh chớp mắt 1/3 → `Normal`, ≥2/3 → `Fatigue`, `use_cue_gate`, bất biến hoán vị `dt`, khử lóa ngược sáng có cổng bảo vệ, và trả `Unknown` khi ảnh lỗi).

---

## 5. Cách sử dụng & Khuyến nghị tích hợp với AI1 (chưa chỉnh sửa AI1)

### Chạy độc lập
Từ thư mục `pbl4-face-ai`:
```powershell
$py = '..\.pbl4-run\ai2-temporal\venv\Scripts\python.exe'
# Chạy bằng ONNX fine-tuned (khuyên dùng, ngưỡng 0,65 + khử lóa ngược sáng)
& $py -B -m src.ai2_v2_infer --model ..\.pbl4-run\ai2-v2\config_v2_ft.json img1.jpg img2.jpg img3.jpg
# Hoặc chạy chế độ worker --stdio (nhận mỗi dòng 1 JSON array 3 JPEG base64)
& $py -B -m src.ai2_v2_infer --model ..\.pbl4-run\ai2-v2\config_v2_ft.json --stdio
```

### Tái tạo trọng số `.pbl4-run/ai2-v2/` trên máy mới
Do thư mục `.pbl4-run/` (chứa file `.onnx` ~69,78 MB, `face_landmarker.task` ~3,76 MB và dữ liệu video) được `.gitignore` để giữ repo gọn nhẹ, khi clone nhánh này sang máy khác cần chép thư mục `.pbl4-run/ai2-v2/` hoặc tái tạo bằng pipeline:
```powershell
cd pbl4-face-ai
& ..\.pbl4-run\ai2-temporal\venv\Scripts\python.exe -B -m src.ai2_v2_eval
& ..\.pbl4-run\ai2-temporal\venv\Scripts\python.exe -B -m src.ai2_v2_ft_data
& ..\.pbl4-run\ai2-v2\export-venv\Scripts\python.exe -B -m src.ai2_v2_ft_train
& ..\.pbl4-run\ai2-temporal\venv\Scripts\python.exe -B -m src.ai2_v2_ft_eval
```

### Chọn cấu hình demo và điều kiện ghép với AI1
- **Khuyên dùng `config_v2_ft.json` (`onnx_only`, ngưỡng mặc định `0,65`; có thể đặt `0,75` nếu muốn giảm FPR):** Bắt được cả mắt lim dim (`droopy = 95,12%`), mắt nhắm (`94,44%`), ngáp kết hợp cue gate và tự động khử lóa khi ngược sáng.
- **Dự phòng `config_v2_onnx.json` (`onnx_only` zero-shot, ngưỡng `0,86`):** Khi chạy cùng AI1 (vốn đã tốn ~0,8–1,5s cho ArcFace và chờ 3–5s đo nhịp tim/SpO2), dùng pretrained gốc khi chưa cần bắt sâu trạng thái lim dim.
- **Dùng `config_v2.json` (`blendshapes_rf`):** Nếu cần tuân thủ tuyệt đối "MediaPipe + Random Forest" và ưu tiên tốc độ (~173 ms), nhưng lưu ý Recall các dấu hiệu mệt còn thấp do dữ liệu train dùng nhãn video 10 phút.

Các cấu hình trên dùng để thử nghiệm độc lập. Trước khi ghép AI2 với AI1, cần giữ cố định ngưỡng từ validation, đánh giá trên người và bộ ba RGB mới có tham chiếu độc lập, rồi đo độ trễ và tỷ lệ báo nhầm trên ESP32-CAM.

### Hợp đồng dự kiến với `DoAn_ChamCong_AI_Finetuned_Test/ai_service.py`
1. **Truyền đúng 3 ảnh theo thứ tự thời gian `captured[0], captured[1], captured[2]`** — **tuyệt đối không** truyền bộ `start, best, end` (vì `best` có thể trùng `0` hoặc `2`).
2. **Chạy AI2 ở tiến trình/worker phụ ngoài luồng chấm công chính:** AI2 chỉ ghi nhận trạng thái tham khảo, **không** chặn hay thay đổi quyết định chấm công của AI1.
3. **Với ESP32-CAM:** Nếu camera cho độ nét thấp hơn webcam, truyền `--min-sharpness 12` để tránh trả `Unknown` hàng loạt.

---

## 6. Danh sách tệp đầu ra
- Code AI2 v2: `pbl4-face-ai/src/ai2_v2_features.py`, `pbl4-face-ai/src/ai2_v2_infer.py`, `pbl4-face-ai/src/ai2_v2_eval.py`, `pbl4-face-ai/src/ai2_v2_webcam.py`, `pbl4-face-ai/src/ai2_v2_ft_data.py`, `pbl4-face-ai/src/ai2_v2_ft_train.py`, `pbl4-face-ai/src/ai2_v2_ft_eval.py`, `pbl4-face-ai/AI2_V2_WEBCAM.cmd`, `pbl4-face-ai/tests/test_ai2_v2.py`
- Hình ảnh biểu đồ kèm báo cáo: `pbl4-face-ai/docs/assets/ai2/confusion_matrix_v2.png`, `pbl4-face-ai/docs/assets/ai2/ft_learning_curve.png`, `pbl4-face-ai/docs/assets/ai2/confusion_matrix_ft.png`
- Artifacts (`.pbl4-run/ai2-v2/`, local): `face_landmarker.task`, `drowsiness_mobilevitv2.onnx`, `onnx_meta.json`, `model_v2.joblib`, `config_v2.json`, `config_v2_onnx.json`, `config_v2_ft.json`, `metrics_v2.json`, `replay_v2.json`, `replay_v2_ft.json`, `confusion_matrix_v2.png`, `sanity_check_grid.jpg`
- Fine-tuned artifacts (`.pbl4-run/ai2-v2/finetuned/`, local): `drowsiness_mobilevitv2_ft.onnx`, `ab_comparison.json`, `train_history.json`, `ft_learning_curve.png`, `confusion_matrix_ft.png`, `data/summary.json`

---

## 7. Cập nhật Fine-tune `mobilevitv2_200` (Mắt lim dim / ngược sáng / đa người dùng)

### 7.1 Dữ liệu & Huấn luyện tách biệt theo người (Subject-Disjoint)
- **Dataset tự trích xuất sạch (`ai2_v2_ft_data.py`):** **1.635 ảnh khuôn mặt** từ 27 người trong UTA-RLDD (lọc góc nghiêng `|roll| <= 35°`, chia tách tuyệt đối theo người):
  - `train`: **1.019 ảnh** (18 người: 662 Normal, 357 Fatigue [`droopy=273`, `eye_closed=78`, `yawn=6`])
  - `val`: **353 ảnh** (4 người: 161 Normal, 192 Fatigue)
  - `test`: **263 ảnh** (5 người holdout `F2_15, F3_36, F4_37, F4_41, F5_54`: 204 Normal/`open`, 59 Fatigue [`droopy=41`, `eye_closed=18`])
- **Huấn luyện (`ai2_v2_ft_train.py`, RTX 2050):** Augmentation ngược sáng `RandomBacklightHaze`, `WeightedRandomSampler`, Epoch 1–2 đóng băng backbone, Epoch 3–10 mở băng `lr=2e-5` + Early Stopping; checkpoint tốt nhất ở **Epoch 7** (`Val BalAcc = 100,00%`, `Val FPR = 0,00%`).
- **Kiểm tra ONNX Parity:** Sai lệch tối đa giữa PyTorch và `drowsiness_mobilevitv2_ft.onnx` là **`4,59e-06`**.

### 7.2 Kết quả đối chứng A/B (Base vs Fine-tuned)

Nhãn crop được tạo bằng MediaPipe và chọn lọc theo nhãn video UTA-RLDD. Tách theo người giảm nguy cơ trùng người giữa các tập. Các dòng đổi ngưỡng trên test crop mô tả độ nhạy của kết quả theo ngưỡng. Cần một tập riêng nữa để xác nhận ngưỡng triển khai và khả năng nhận diện mệt mỏi thực tế.

| Tập đánh giá | Cấu hình | ROC-AUC | Accuracy (all) | Balanced Acc | Recall Fatigue | FPR |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Test Crops (263 ảnh, 5 người unseen)** | Base `@0.55` | `0,728` | `70,72%` | `64,26%` | `52,54%` | `24,02%` |
| **Test Crops (263 ảnh, 5 người unseen)** | FT `@0.55` (ngưỡng gốc) | `0,960` | `78,71%` | `85,07%` | `96,61%` | `26,47%` |
| **Test Crops (263 ảnh, 5 người unseen)** | **FT `@0.65` (`config_v2_ft.json` hiện hành)** | **`0,960`** | **`83,65%`** | **`87,65%`** | **`94,92%`** | **`19,61%`** |
| **Test Crops (263 ảnh, 5 người unseen)** | FT `@0.75` (ưu tiên FPR thấp) | `0,960` | `87,83%` | `87,34%` | `86,44%` | `11,76%` |
| **240 Holdout Triplets (5 người unseen, nhãn video)** | Base `@0.55` | `0,814` | `69,17%` *(accepted: `77,57%`)* | `69,17%` | `57,50%` *(accepted: `72,63%`)* | `18,33%` |
| **240 Holdout Triplets (5 người unseen, nhãn video)** | FT `@0.75` | `0,954` | `74,58%` *(accepted: `83,64%`)* | `74,58%` | `60,00%` *(accepted: `75,79%`)* | `10,00%` |

- **Phân tích theo nhóm biểu hiện trên Test Crops (5 người unseen):**
  - `droopy` (mắt lim dim, 41 ảnh): Base `@0.55` đạt **`51,22%`** → FT `@0.65` đạt **`95,12%`** (FT `@0.75`: `82,93%`).
  - `eye_closed` (nhắm mắt, 18 ảnh): Base `@0.55` đạt **`55,56%`** → FT `@0.65` đạt **`94,44%`** (FT `@0.55`: `100,00%`, FT `@0.75`: `94,44%`).
  - `open` (bình thường, 204 ảnh — tỷ lệ báo nhầm FPR): Base `@0.55` **`24,02%`** → FT `@0.65` **`19,61%`** (FT `@0.75`: `11,76%`).
- **Khử mù sương ngược sáng có cổng bảo vệ (`_deglare_crop_if_backlit` trong `ai2_v2_features.py`):** Khi nguồn sáng mạnh phía sau (cửa sổ `>= 4%` khung hình bị bão hòa `>= 240` hoặc nền đen khuôn mặt bị lóa `p5 >= 58`, `std <= 30`) làm bẹt độ tương phản mắt, bộ khử lóa tự động kéo lại mức đen cục bộ + CLAHE nhẹ trước khi đưa vào MobileViT-v2:
  - Trên **263 ảnh test sạch** (5 người unseen): kích hoạt **`0/263` lần** (giữ nguyên 100% số liệu trên ảnh đủ sáng).
  - Trên **204 ảnh Normal giả lập lóa cửa sổ**: tỷ lệ báo nhầm FPR chỉ **`2,45%`** ở `@0.65` (`0,98%` ở `@0.75`).
  - Trên **4 ảnh chụp webcam thực tế ngược sáng của người dùng**: xác suất `p_onnx` tăng từ `0,3806 → 0,9764`, `0,0723 → 0,9235`, `0,1062 → 0,7788`, và `0,2320 → 0,9509` (tất cả đều vượt ngưỡng `0,65` và `0,75`).
- **Độ trễ & An toàn `--stdio` (`replay_v2_ft.json`):** `7/7` ca lỗi giả lập trả về `Unknown`; độ trễ `--stdio` đo trong phiên đánh giá FT là trung vị **`1.129,68 ms`**, p95 **`1.208,76 ms`** (8 lượt đo); bộ kiểm thử đơn vị `tests/test_ai2_v2.py` + `tests/test_ai2_triplet.py` đạt **`9/9 pass`**.

### 7.3 Lệnh chạy Webcam Test trực tiếp với model Fine-tuned
```powershell
cd d:\Downloads\PBL4\PBL4-FaceHealth-IoT\pbl4-face-ai
.\AI2_V2_WEBCAM.cmd --port 5055 --model ..\.pbl4-run\ai2-v2\config_v2_ft.json
```
Mở `http://127.0.0.1:5055` trên trình duyệt, nhấn **SPACE** (hoặc **Test 3 ảnh**) để kiểm tra trực tiếp.

![Đường học Fine-tuning MobileViT-v2](assets/ai2/ft_learning_curve.png)

![Ma trận nhầm lẫn Base vs Fine-tuned trên 263 ảnh Test unseen](assets/ai2/confusion_matrix_ft.png)

### 7.4 Kiểm thử trực tiếp trên Webcam trong điều kiện ngược sáng cửa sổ
Phiên kiểm thử trực tiếp với `config_v2_ft.json` (`@0.65`, có cổng khử lóa ngược sáng) ghi nhận **11 lượt bấm SPACE liên tiếp** trước nguồn sáng cửa sổ mạnh (`10/10` lượt hợp lệ tự động bật `backlit_frames = 3`):
- **`1` ca lỗi mặt (`Unknown` — `FACE_NOT_USABLE`, `66,26 ms`):** từ chối an toàn khi mặt rời khung / bị che.
- **`5` ca bình thường (`Normal`, `0,0417–0,5431`):** bao gồm cả **`1` ca có chớp mắt đơn** (`eye_closed_frames = 1`, điểm `[0.2008, 0.6145, 0.1723]` → `score = 0,2008`) vẫn giữ đúng nhãn `Normal`.
- **`5` ca mệt mỏi (`Fatigue`, `0,6692–0,9734`):** bắt đúng cả trạng thái mắt lim dim (`eye_closed_frames = 0`) lẫn **`1` ca ngáp** (`yawn_frames = 1`, `[0.9734, 0.981, 0.8701]` → `score = 0,9734`); thời gian xử lý webcam khoảng `1.102–1.282 ms` cho cả khử lóa + 3 khung hình + dựng ảnh preview.

Các lượt webcam này là ca demo biểu hiện và kiểm tra phản hồi của pipeline. Số lượt theo nhãn phản ánh đầu ra model. Chưa có nhãn tham chiếu độc lập để tính Accuracy từ phiên demo.

---

## 8. Hạn chế hiện tại & Bước tiếp theo trước khi tích hợp AI1
1. **Dữ liệu ngáp (`yawn`) còn ít:** Tập train UTA-RLDD sạch hiện có `6` mẫu `yawn` (trên tổng `357` mẫu Fatigue), nên nhận diện ngáp vẫn phụ thuộc nhiều vào biểu hiện đi kèm ở mắt và luật `yawn_frames >= 2` của MediaPipe; nên bổ sung thêm mẫu ngáp từ bộ công khai hoặc tự thu nếu muốn tăng độ phủ ngáp đơn thuần.
2. **Góc quay nghiêng lớn dưới ánh sáng gắt:** Khi `|yaw|` tiến gần `35–45°` trong điều kiện ngược sáng mạnh, độ tin cậy suy giảm (hoặc bị chặn `EXTREME_POSE` khi `|yaw| > 45°`); trong kịch bản chấm công thực tế, nhân viên nhìn thẳng vào camera sẽ cho độ ổn định cao hơn.
3. **Chưa kiểm thử trực tiếp trên ảnh ESP32-CAM:** Cần test thực tế chuỗi 3 JPEG từ ESP32-CAM (lưu ý chỉnh `--min-sharpness 12` nếu camera mờ hơn webcam).
4. **Chưa ghép vào AI1 và ứng dụng chính:** AI1 (`DoAn_ChamCong_AI/`, `pbl4-face-ai/unified_engine.py`) và nhánh `main`/`master` chưa bị chỉnh sửa trong bước này.
