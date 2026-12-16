# Google Colab (tùy chọn)

Pipeline chính được chạy bằng các script trong `scripts/`; notebook không chứa dữ liệu sinh trắc học mẫu. Colab chỉ dùng khi nhóm có quyền tải dữ liệu và checkpoint lên dịch vụ đó. Không upload `.env`, thông tin đăng nhập, ảnh nhân viên hay embedding nếu chưa có chấp thuận và căn cứ sử dụng phù hợp.

Trong runtime Colab, cài PyTorch tương thích CUDA bằng lệnh chính thức tương ứng với runtime, sau đó cài `requirements-gpu.txt`. Chuyển dataset vào cấu trúc `dataset/raw/`, rồi chạy tuần tự audit, align, split, train, export, validation. Chỉ đánh giá test sau khi đã khóa cấu hình. Không đồng bộ dữ liệu sinh trắc học trở lại kho Git.


## LFW GPU pilot notebook

The executable notebook is lfw_colab_gpu_pilot.ipynb. It requires a manually uploaded bundle created by scripts/package_colab_bundle.py, checks the selected Colab GPU, builds runtime-specific configs and invokes the existing PyTorch trainer/exporter/evaluator. It does not download LFW or upload to Google Drive. Use it only after reviewing LFW rights and authorizing cloud processing of the dataset.
