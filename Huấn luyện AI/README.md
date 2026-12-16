# PBL4 ArcFace Training — dự án nghiên cứu tách biệt

Dự án này kiểm tra và tinh chỉnh riêng backbone nhận diện 512 chiều của `buffalo_l` bằng PyTorch và ArcFace. Mã nguồn, môi trường, dữ liệu bổ sung, checkpoint và báo cáo nằm trong `C:\PBL4_ArcFace_Training`. Dự án không sửa ứng dụng chấm công.

**Trạng thái cập nhật 2026-11-24:** DigiFace-1M subset đã chuẩn bị và audit; Buffalo IResNet50 được fine-tune CPU pilot thật một epoch/5 optimizer steps; có checkpoint, validation/test thăm dò, ONNX export và parity. Đây **không phải GPU full training** và không chứng minh chất lượng trên người thật. Máy không có CUDA. Xem [audit thực thi](reports/07_execution_audit.md), [baseline](reports/08_baseline_validation.md), [CPU pilot](reports/09_cpu_pilot_execution.md), [GPU readiness](reports/10_gpu_readiness.md) và [báo cáo PBL4](reports/PBL4_AI1_TRAINING_FINAL.md).

## Kết quả DigiFace hiện tại

- R-UDA chấp thuận do nhóm cung cấp được lưu trong `reports/digiface_ruda_acceptance.json`; chỉ nghiên cứu học thuật phi thương mại. Không dùng dữ liệu/kết quả để cải thiện sản phẩm/dịch vụ thương mại. Cloud processing cần được nhóm/cơ sở đào tạo cho phép riêng; chưa có dữ liệu được gửi lên cloud.
- Subset: 100 identities ×72 = 7.200 ảnh raw; 7.182 crop 112×112 hợp lệ, 18 ảnh bỏ qua có lý do. Train 4.309 ảnh/60 IDs; validation 60 rows/20 IDs; test 60 rows/20 IDs. Audit không phát hiện leakage identity/path/hash.
- Baseline Buffalo trên validation: 29/30 known đúng, FAR 0/15 unknown, FRR 1/30, open-set 44/45; threshold chỉ hiệu chỉnh từ validation và có độ bất định cao.
- CPU pilot dùng 5 identities ×2 ảnh, batch 2, một epoch, 5 optimizer steps. Loss ghi thật 32.2977; 28 tensor backbone thay đổi. Model pilot cho cùng tỉ lệ nhận diện như Buffalo gốc trong các split nhỏ; chưa có căn cứ cho thấy tốt hơn.
- Checkpoint `checkpoints/cpu_pilot/cpu_pilot_20261124_run01/best.pt`; ONNX `models/finetuned/cpu_pilot/cpu_pilot_20261124_run01/iresnet50_arcface_cpu_pilot.onnx`. ONNX/PyTorch parity PASS trên 6 crop validation thật.
- Lệnh điều phối: `python scripts/run_pipeline.py --mode all-local --run-id cpu_pilot_20261124_run01`. Lệnh không upload dữ liệu; pipeline tái sử dụng artifact hợp lệ và chỉ mở test sau selection lock.
- Colab notebook: [digiface_arcface_colab_gpu.ipynb](notebooks/digiface_arcface_colab_gpu.ipynb), trạng thái `READY_UNVERIFIED_ON_GPU`. Gói code GPU handoff mới và aligned-data bundle riêng trong `results/colab_bundles/`; tạo bundle không upload chúng. Chi tiết ở [GPU handoff report](reports/11_GPU_HANDOFF_READY.md).

LFW là một phương án cũ chưa sử dụng trong thí nghiệm hiện tại; archive LFW chưa tải. Các công cụ LFW-specific trong repo không đại diện cho dữ liệu hoặc kết quả DigiFace hiện tại.

## Buffalo gốc và Buffalo tinh chỉnh

- **Buffalo gốc** là mô hình `w600k_r50.onnx` được AI1 dùng để tạo embedding. Dự án lưu bản gốc trong `models/original/buffalo_l/` và không ghi đè nó.
- **Buffalo tinh chỉnh** là cùng backbone ResNet50/IResNet50 được khởi tạo từ các trọng số ONNX trên rồi cập nhật bằng loss ArcFace với danh tính trong tập huấn luyện. Lớp phân loại ArcFace chỉ tồn tại trong lúc huấn luyện; mô hình đầu ra vẫn là embedding 512 chiều.
- Không có SVM hay MLP đứng sau embedding. Danh tính được so khớp bằng MAX Cosine trên gallery do chính từng mô hình tạo.
- Tinh chỉnh có thể làm kết quả kém hơn. Chỉ tập xác thực được dùng chọn epoch/ngưỡng; tập kiểm thử bị khóa đến khi cấu hình và checkpoint được đóng băng.

## ResNet50 và ArcFace

ResNet50 là backbone convolutional tạo biểu diễn khuôn mặt. Trong `buffalo_l`, kiến trúc thực tế là IResNet50 với các stage `[3, 4, 14, 3]`, đầu vào khuôn mặt đã căn chỉnh 112×112 và đầu ra 512 chiều. Vectơ đầu ra được chuẩn hóa L2 trước khi so cosine.

ArcFace loss chuẩn hóa embedding và trọng số lớp, sau đó thêm biên góc vào logit của danh tính đúng. Điều này huấn luyện backbone tạo không gian embedding phân biệt danh tính. ArcFace head không được xuất cùng mô hình suy luận.

- **Epoch:** một lượt qua toàn bộ ảnh train.
- **Batch size:** số ảnh cập nhật cùng lúc; batch lớn cần thêm VRAM/RAM.
- **Learning rate:** độ lớn bước cập nhật trọng số; tăng quá cao có thể làm hỏng mô hình pretrained.

Các giá trị trong `configs/train.yaml` là giá trị khởi đầu để thử, không phải tham số đã tối ưu hoặc khuyến nghị y tế/nhận diện.

## Cài đặt Windows

Mở PowerShell trong `C:\PBL4_ArcFace_Training`:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

### Chạy CPU

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cpu.txt
.\.venv\Scripts\python.exe scripts\check_environment.py
```

### Chạy GPU NVIDIA

Chọn bản PyTorch CUDA khớp driver theo [trang cài đặt PyTorch chính thức](https://pytorch.org/get-started/locally/), rồi cài ONNX Runtime GPU và các gói còn lại:

```powershell
.\.venv\Scripts\python.exe -m pip install torch
.\.venv\Scripts\python.exe -m pip install -r requirements-gpu.txt
.\.venv\Scripts\python.exe -m pip install --no-deps insightface==2.0
.\.venv\Scripts\python.exe scripts\check_environment.py
```

Lệnh `pip install torch` ở trên phải được thay bằng lệnh cụ thể do bộ chọn PyTorch chính thức đưa ra cho CUDA của máy. Không cài đồng thời `onnxruntime` và `onnxruntime-gpu` trong cùng môi trường. Huấn luyện dùng CUDA khi `device: auto` nhìn thấy CUDA; bộ đánh giá ONNX gốc hiện cố ý chạy CPU để có baseline tái lập. Máy đã kiểm tra cho báo cáo dùng `torch 2.2.2+cpu`, không phát hiện CUDA khả dụng.

### Dùng Google Colab khi máy không có GPU

Có thể clone/copy **mã nguồn** và cài môi trường trên runtime Colab. Chỉ tải ảnh khuôn mặt lên Colab sau khi nhóm có quyền xử lý, sự đồng ý phù hợp và chấp thuận nơi lưu trữ. Không tải dữ liệu nhân viên, embedding, checkpoint riêng hay bí mật dự án lên Drive/Colab mặc định. Giữ `dataset/`, `models/`, `checkpoints/` ngoài Git. Có thể chạy toàn bộ pipeline trên máy cục bộ để giữ sinh trắc học tại chỗ.

## Thêm dữ liệu

Đặt ảnh gốc theo cấu trúc sau; dùng bí danh thay cho tên thật:

```text
dataset/raw/
  person_0001/
    session_2026_01/
      img_001.jpg
  person_0002/
    session_2026_02/
      img_001.jpg
```

Mỗi thư mục cấp một là một danh tính. Mỗi `session_*` phải tương ứng một lần chụp riêng biệt, chẳng hạn một ngày hoặc buổi chụp. Tạo `dataset/raw/sessions.csv` theo mẫu `dataset/sessions_template.csv`, với một dòng cho mỗi ảnh:

```csv
path,session_id
person_0001/session_2026_01/img_001.jpg,session_2026_01
person_0001/session_2026_02/img_002.jpg,session_2026_02
```

Chỉ dùng dữ liệu có nguồn và quyền sử dụng hợp lệ. Không đặt tên thật, mã nhân viên hay thông tin cá nhân vào tên thư mục nếu không cần thiết.

## Kiểm tra và căn chỉnh ảnh

Chạy kiểm tra đọc ảnh, nhãn, số ảnh, trùng SHA-256, gần trùng pHash, độ mờ, độ sáng và kích thước khuôn mặt:

```powershell
.\.venv\Scripts\python.exe scripts\audit_dataset.py --detector models\original\buffalo_l\det_10g.onnx
```

Kết quả được ghi ở `results/metrics/dataset_audit.json` và `.csv`. Không ảnh nào bị xóa tự động. Khi không truyền `--detector`, chương trình ghi rõ số mặt chưa được kiểm tra.

Căn chỉnh bằng SCRFD cục bộ của Buffalo và đúng `face_align.norm_crop` 5 điểm ở 112×112:

```powershell
.\.venv\Scripts\python.exe scripts\preprocess_dataset.py
```

Ảnh không đọc được, không có đúng một mặt hoặc không căn chỉnh được sẽ được ghi vào báo cáo bỏ qua; ảnh raw vẫn giữ nguyên. Lệnh từ chối ghi đè thư mục `dataset/processed` đã có nội dung. Sau khi kiểm tra kết quả, nếu cần chạy lại, hãy dùng `--processed` và `--manifest` trỏ sang thư mục phiên bản mới.

AI1 đưa ảnh màu BGR qua căn chỉnh 5 landmark, sau đó InsightFace đảo kênh khi tạo blob, dùng `input_mean=127.5`, `input_std=127.5`, kích thước 112×112 và đưa giá trị về khoảng [-1,1]. Dataset loader trong dự án dùng cùng quy ước RGB [-1,1].

## Chia train/validation/test

```powershell
.\.venv\Scripts\python.exe scripts\split_dataset.py --seed 20261122
```

Bộ chia phân tách danh tính giữa train, danh tính đăng ký validation, danh tính đăng ký test và danh tính người lạ cho từng tập đánh giá. Với mỗi danh tính đã đăng ký, gallery và probe lấy từ các session khác nhau. File danh sách được lưu ở `dataset/splits/{train,validation,test}.jsonl`; `labels.json` chỉ ánh xạ lớp train. Nếu có dưới 6 danh tính hoặc thiếu metadata session, split không được đánh dấu sẵn sàng. Dưới 20 danh tính sẽ có cảnh báo về độ yếu thống kê. Không dùng test để chọn epoch hoặc ngưỡng.

## Xác minh trọng số và huấn luyện

Kiểm tra lại trọng số gốc và tương thích trước khi huấn luyện:

```powershell
.\.venv\Scripts\python.exe scripts\verify_weights.py
```

Báo cáo sẽ được ghi ở `reports/02_weight_compatibility.json`. Huấn luyện bị chặn nếu trạng thái không phải `VERIFIED`, hash trọng số đổi, split không sẵn sàng, dataset rỗng, chỉ có một lớp, loss/gradient không hữu hạn hoặc không cập nhật được backbone.

Chạy cấu hình hiện tại:

```powershell
.\.venv\Scripts\python.exe scripts\train.py --config configs\train.yaml
```

`freeze_mode: partial` và `train_from: layer3` chỉ mở các stage cuối cùng cùng projection; `freeze_mode: full` mở toàn backbone (ngoại trừ hệ số BatchNorm 1D được giữ cố định như cấu hình gốc). Chọn `device: cuda` để bắt buộc có CUDA; `auto` tự chọn CUDA hoặc CPU. Chạy CPU với ResNet50 có thể rất chậm.

Lệnh trên lưu `checkpoints/best.pt`, `checkpoints/latest.pt`, log CSV, cấu hình thí nghiệm và biểu đồ loss/validation. `best.pt` được chọn bằng macro F1 validation tại ngưỡng đã hiệu chỉnh trên validation theo `target_far`. Tiếp tục từ checkpoint bằng cách đặt `resume_from: checkpoints/latest.pt` trong YAML rồi chạy lại. Bất kỳ cấu hình mới nào cần được ghi lại trong báo cáo; đổi cấu hình sau khi xem test làm mất giá trị kiểm thử cuối cùng.

## Xuất và đánh giá

Sau khi có checkpoint huấn luyện thật:

```powershell
.\.venv\Scripts\python.exe scripts\export_onnx.py --checkpoint checkpoints\best.pt
.\.venv\Scripts\python.exe scripts\evaluate.py --split validation
```

Exporter bỏ ArcFace head, xuất backbone 512D và kiểm tra ORT với nhiều đầu vào. Kết quả xuất nằm trong `models/finetuned/`, báo cáo ở `reports/onnx_export_verification.json`. Lệnh đánh giá tạo embedding riêng cho Buffalo gốc và Buffalo tinh chỉnh, tạo gallery riêng cho từng mô hình, dùng MAX Cosine và hiệu chỉnh ngưỡng riêng trên validation. Khi ONNX tinh chỉnh đã có, cả hai backbone được so trên ONNX Runtime CPU. CSV/JSON và biểu đồ thật được ghi trong `results/comparisons`, `results/metrics` và `results/charts`.

Chỉ mở tập test sau khi chọn mô hình, kiểm tra validation, xuất ONNX và khóa các tệp cấu hình/checkpoint:

```powershell
.\.venv\Scripts\python.exe scripts\freeze_selection.py
.\.venv\Scripts\python.exe scripts\evaluate.py --split test
```

Nếu cấu hình, trọng số gốc, checkpoint hoặc mô hình ONNX thay đổi sau khi khóa, chương trình từ chối test cho đến khi có một quy trình đánh giá độc lập mới.

## Cách đọc số đo và biểu đồ

- Training loss giảm không tự chứng minh nhận diện tốt hơn. Theo dõi thêm macro F1, tỷ lệ nhận diện đúng danh tính, từ chối người hợp lệ, chấp nhận người lạ và nhầm danh tính trên validation.
- **Unknown false accept rate** = số probe người lạ bị nhận nhầm / tổng probe người lạ có trong manifest.
- **Known false reject rate** = số probe danh tính đăng ký bị từ chối / tổng probe đăng ký.
- **Misidentification rate** = số probe đăng ký được gán nhầm danh tính / tổng probe đăng ký.
- **No-decision rate** ghi riêng ảnh probe không đọc được, không có embedding hoặc không có gallery hợp lệ.
- Thời gian đo bằng ảnh 112×112 đã căn chỉnh, gồm inference embedding và MAX cosine offline; không gồm camera, căn chỉnh SCRFD hoặc toàn bộ phiên check-in.
- Kích thước baseline là byte của ONNX gốc; mô hình tinh chỉnh ghi byte ONNX đã xuất và byte checkpoint riêng. Không so checkpoint có optimizer/head với file inference như cùng một định dạng.
- Ma trận nhầm lẫn và phân bố điểm cosine chỉ được tạo từ JSON/CSV của lần chạy thật. Hiện chưa có dataset nên chưa có biểu đồ/chỉ số nhận diện nào.

## Giấy phép và dữ liệu sinh trắc học

Mã nguồn InsightFace được công bố theo MIT, nhưng tài liệu chính thức nói các model pretrained công khai (bao gồm Buffalo) chỉ dành cho nghiên cứu phi thương mại nếu chưa có giấy phép riêng. Đồ án học thuật cần tuân thủ điều khoản kèm model; triển khai thương mại cần xác nhận giấy phép trực tiếp với chủ sở hữu. Xem [Model Zoo licensing](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md) và [InsightFace README](https://github.com/deepinsight/insightface#license).

## Lỗi thường gặp

- **`CUDA was requested but ... no available NVIDIA CUDA device`:** cài đúng PyTorch CUDA cho driver hoặc đổi `device` sang `auto`/`cpu`.
- **`Fine-tuning is blocked`:** chạy `verify_weights.py`, kiểm tra đường dẫn và hash trong báo cáo tương thích.
- **Split thiếu session:** bổ sung `dataset/raw/sessions.csv`; không gộp ảnh cùng buổi thành nhiều session để tăng giả tạo số liệu.
- **Ít danh tính/ảnh:** chương trình cảnh báo hoặc chặn split; bổ sung dữ liệu được phép thay vì tạo kết quả giả.
- **Ảnh hỏng/nhiều mặt/mặt nhỏ:** đọc báo cáo từng file, kiểm tra ảnh thủ công và quyết định xử lý có ghi nhận.
- **Hết RAM/VRAM:** giảm `batch_size`, dùng `freeze_mode: partial`, giảm số worker; không đổi kiến trúc hoặc bỏ bước kiểm tra để ép chạy.
- **Hết dung lượng:** giữ `latest.pt`, giải phóng dung lượng trong dự án huấn luyện rồi resume; không dọn cache production.
- **ONNX export/parity fail:** giữ báo cáo lỗi, không dùng model đó cho test cuối hoặc production.


## LFW exploratory pilot (separate from the original attendance system)

The project now has a guarded downloader and LFW-specific split tools. The requested Figshare URL is https://ndownloader.figshare.com/files/5976015; the pinned archive SHA-256 is b47c8422c8cded889dc5a13418c4bc2abbda121092b3533a83306f90d900100a. The expected checksum is also referenced by [scikit-learn's LFW fetcher](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/datasets/_lfw.py).

During this setup the original LFW page could not be reached, and I did not find an explicit license grant for the image archive. A dataset documentation review describes LFW as having no separate license and requests citation of the original paper ([dataset documentation review](https://www.myccp.online/sites/default/files/documents/InstitutionalAssessment/AssessmentResources/2024/GP_4_Dirty_Side_of_Data.pdf)). No LFW archive was downloaded in this run. Review the permission status before running the gated command:

    .\.venv\Scripts\python.exe scripts\prepare_lfw.py --confirm-academic-research-use

If authorized, the script verifies the pinned hash, rejects path traversal/links/special archive entries, refuses to overwrite existing archive/extraction/prepared data, and copies readable images into pseudonymous person_##### folders. It keeps the original archive/extraction and records unreadable files, duplicates and the local identity map. All LFW files are Git-ignored. No data is sent to MariaDB, Colab or Drive by these scripts.

Run the existing audit and aligner with LFW-specific paths so existing generic reports and datasets are preserved:

    .\.venv\Scripts\python.exe scripts\audit_dataset.py --raw dataset\lfw\prepared\raw --detector models\original\buffalo_l\det_10g.onnx --output results\metrics\lfw_raw_audit.json --csv results\metrics\lfw_raw_audit.csv
    .\.venv\Scripts\python.exe scripts\preprocess_dataset.py --raw dataset\lfw\prepared\raw --processed dataset\lfw\prepared\processed --detector models\original\buffalo_l\det_10g.onnx --manifest dataset\lfw\prepared\processed\manifest.jsonl

The LFW split command uses image hashes and identity roles; it does not invent capture sessions. The following small pilot allocation requires enough successfully aligned identities and at least two unique images for every train/known identity. Change the counts only after reviewing the audit and preprocessing reports:

    .\.venv\Scripts\python.exe scripts\split_lfw.py --seed 20261122 --train-identities 8 --validation-known-identities 2 --test-known-identities 2 --unknown-identities-per-split 2 --train-images-per-identity 2

This creates disjoint train, validation and test identities. Each known evaluation identity gets one gallery image and distinct probe image(s); unknown identities never enter the gallery. Exact duplicate bytes are excluded from split rows and counted. Split records pin hashes of aligned images. Since LFW supplies no capture-session labels, the reports explicitly say that gallery/probe session independence is unverified. LFW is only an exploratory study and may overlap Buffalo's pretraining data.

The separate configs/lfw_train.yaml is a one-epoch, batch-one, layer4-only pilot configuration for limited CPU resources. It is not a tuned final training recipe. After reviewing the dataset and hardware, update that file before running:

    .\.venv\Scripts\python.exe scripts\train.py --config configs\lfw_train.yaml
    .\.venv\Scripts\python.exe scripts\export_onnx.py --checkpoint checkpoints\lfw_pilot\best.pt --output models\finetuned\lfw_pilot.onnx --report reports\lfw_pilot_onnx_export_verification.json --device cpu
    .\.venv\Scripts\python.exe scripts\evaluate.py --config configs\lfw_evaluation.yaml --split validation
    .\.venv\Scripts\python.exe scripts\freeze_selection.py --evaluation-config configs\lfw_evaluation.yaml --export-report reports\lfw_pilot_onnx_export_verification.json
    .\.venv\Scripts\python.exe scripts\evaluate.py --config configs\lfw_evaluation.yaml --split test

The evaluator honors the LFW-specific processed-data paths and creates timestamped results instead of overwriting earlier comparisons. The test lock hashes the configs, models, checkpoint and split manifests. It is still an exploratory test, not a final independent evaluation.

### Manual Colab option

After checking the LFW usage rights and manually reviewing the split, create a local bundle:

    .\.venv\Scripts\python.exe scripts\package_colab_bundle.py --output dataset\lfw\colab_upload_bundle.zip

This bundle contains code, the Buffalo recognition ONNX, aligned LFW images and split manifests. It excludes the raw archive and identity-name map. The script never uploads the bundle. Open [lfw_colab_gpu_pilot.ipynb](notebooks/lfw_colab_gpu_pilot.ipynb) in Colab and manually upload the bundle only if cloud processing is authorized. The notebook checks the runtime GPU, uses the existing trainer and evaluator, and does not mount Drive or transfer files automatically.



## DigiFace-1M thăm dò

DigiFace-1M được điều chỉnh bởi Research Use of Data Agreement v1.0 của Microsoft. Nhóm phải tự đọc và chấp thuận giới hạn nghiên cứu phi thương mại trước khi tải. Công cụ không gửi yêu cầu mạng nếu thiếu cờ --accept-ruda-noncommercial. Cờ này chỉ mở khóa thao tác trong chương trình, không phải việc chấp thuận thay nhóm.

Shard P1 có 72 ảnh/người, gồm 2.000 danh tính và 144.000 ảnh; kích thước toàn shard đo qua HTTP HEAD là 2.938.553.163 byte. Máy chủ quảng bá hỗ trợ HTTP byte range. Công cụ chỉ đọc các entry của 100–300 danh tính đã chọn, không lưu toàn shard. Trước khi lấy ảnh, công cụ kiểm tra dung lượng và để lại 4 GiB trống. Hiện môi trường chỉ thấy ổ C:.

Sau khi nhóm đã chấp thuận điều khoản, chạy tại PowerShell trong C:\PBL4_ArcFace_Training:

    .\.venv\Scripts\python.exe scripts\prepare_digiface.py --identities 100 --seed 20261122 --accept-ruda-noncommercial
    .\.venv\Scripts\python.exe scripts\audit_dataset.py --raw dataset\digiface\selected\raw --detector models\original\buffalo_l\det_10g.onnx --output results\metrics\digiface_raw_audit.json
    .\.venv\Scripts\python.exe scripts\preprocess_dataset.py --raw dataset\digiface\selected\raw --processed dataset\digiface\processed_320 --manifest dataset\digiface\processed_320\manifest.jsonl --detector models\original\buffalo_l\det_10g.onnx --detector-size 320 --cpu-threads 2 --progress-every 100
    .\.venv\Scripts\python.exe scripts\split_digiface.py
    .\.venv\Scripts\python.exe scripts\check_environment.py
    .\.venv\Scripts\python.exe scripts\train.py --config configs\train_digiface_gpu.yaml
    .\.venv\Scripts\python.exe scripts\export_onnx.py --checkpoint checkpoints\digiface_gpu\best.pt --output models\finetuned\digiface\iresnet50_arcface_digiface.onnx --report reports\digiface_onnx_export_verification.json --device cuda
    .\.venv\Scripts\python.exe scripts\evaluate.py --config configs\evaluation_digiface.yaml --split validation
    .\.venv\Scripts\python.exe scripts\freeze_selection.py --train-config configs\train_digiface_gpu.yaml --evaluation-config configs\evaluation_digiface.yaml --checkpoint checkpoints\digiface_gpu\best.pt --lock results\metrics\digiface\test_selection.lock.json --export-report reports\digiface_onnx_export_verification.json
    .\.venv\Scripts\python.exe scripts\evaluate.py --config configs\evaluation_digiface.yaml --split test

Splitter hiện dùng 60 danh tính train, 15 validation-known, 15 test-known, cùng 5 danh tính unknown riêng cho mỗi tập đánh giá. Mỗi người đã đăng ký có một ảnh gallery và hai probe khác ảnh. Danh tính, đường dẫn ảnh và SHA-256 không giao nhau giữa train, validation và test. Dataset không cung cấp metadata phiên chụp nên không tuyên bố đánh giá khác phiên. Đây là thăm dò tổng hợp-trên-tổng hợp, không phải benchmark nhân viên/webcam.

#### Trạng thái lần chạy ngày 23-11-2026

Nhóm đã xác nhận chấp thuận Microsoft R-UDA cho nghiên cứu học thuật phi thương mại; bản ghi xác nhận người dùng cung cấp nằm ở `reports/digiface_ruda_acceptance.json`. Không dùng dữ liệu/kết quả để cải thiện sản phẩm thương mại. Đã lấy 100 danh tính × 72 ảnh từ shard P1 qua HTTP Range: 7.200/7.200 ảnh đọc được, 0 ảnh hỏng; toàn archive 2,94 GB không được lưu. Dung lượng dữ liệu ảnh thô là 145.786.328 byte, transfer Range là 256.738.966 byte.

Raw audit phát hiện 0 nhóm trùng chính xác và 1 cặp gần trùng (được ghi lại, không tự loại). SCRFD 320×320, ngưỡng 0,5 căn chỉnh được 7.182 ảnh thành 112×112; 18 ảnh bị đánh dấu bỏ qua (16 không phát hiện mặt, 2 phát hiện nhiều mặt). Split thực tế gồm 4.309 ảnh train, 60 validation và 60 test, với 100 danh tính tách biệt. Máy hiện không có CUDA. Đã chạy đúng một optimizer step CPU trên hai crop thật: 28/28 tensor tham số backbone được cập nhật; đây chỉ là kiểm tra đường truyền gradient, không phải huấn luyện hoàn chỉnh và không phải kết quả độ chính xác. Chưa tạo checkpoint huấn luyện, chưa xuất ONNX và chưa đánh giá nhận diện.

Notebook [DigiFace ArcFace Colab GPU](notebooks/digiface_arcface_colab_gpu.ipynb) chuẩn bị lệnh chạy trên GPU và dùng trainer/evaluator hiện có. Notebook không tải dataset, không mount Drive và không tự chuyển dữ liệu. Chỉ xử lý tại Colab sau khi nhóm/cơ sở đào tạo cho phép theo R-UDA; người dùng phải tự tải riêng code ZIP và data ZIP vào `/content` sau khi đã chấp thuận cloud. Notebook hỏi một token xác nhận, kiểm tra CRC/SHA-256 và giải nén an toàn, kiểm tra đúng 7.182 crop và 4.309 ảnh Train, chọn batch theo VRAM, fine-tune ArcFace, xuất/parity ONNX, đánh giá validation và tạo ZIP kết quả tải về. Không mount Drive, không tự tải/upload dữ liệu. Một handoff ZIP cũ có thể được tải vào runtime để resume; notebook xác minh cả manifest và cặp `latest.pt`/`best.pt`.

Sau validation, nhấn Enter để bỏ qua tập test đã xem; chỉ gõ token trong notebook nếu muốn chạy test đó như kết quả thăm dò sau khi selection lock. Đánh giá khoa học cuối cần tập test độc lập mới. Xem `reports/11_GPU_HANDOFF_READY.md` để biết bundle SHA-256, thao tác Colab và cách tải kết quả.

Ứng viên nhỏ hơn là AgeSynth: 520,3 MB, giấy phép CC BY-NC-SA 4.0. Dữ liệu là latent vector và tham số, không phải crop mặt sẵn; để tạo ảnh còn cần StyleGAN2 FFHQ với điều khoản NVIDIA riêng về nghiên cứu/đánh giá phi thương mại. AgeSynth chưa được chọn hoặc tải.
