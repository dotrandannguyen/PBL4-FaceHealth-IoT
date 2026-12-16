from __future__ import annotations
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CELL_ROOT=ROOT/'scripts/colab_cells'
OUTPUT=ROOT/'notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb'
STAGES=[
('01_bootstrap.py','Bootstrap và giải nén có kiểm tra'),
('02_environment.py','GPU/CUDA và dependency'),
('03_dataset.py','Kiểm tra DigiFace và R-UDA'),
('04_verify_weights.py','Xác minh Buffalo ONNX/PyTorch'),
('05_train.py','ArcFace GPU training'),
('06_validation.py','Kiểm tra checkpoint bằng validation'),
('07_model_selection.py','Chọn checkpoint bằng validation'),
('08_export.py','Export ONNX và parity'),
('09_evaluate.py','So sánh validation và khóa test'),
('10_finalize.py','Báo cáo thực nghiệm và ZIP handoff'),
('11_download_or_resume.py','Tải kết quả hoặc đóng gói resume'),
]
backup=None
if OUTPUT.exists():
    stamp=__import__('datetime').datetime.now().strftime('%Y%m%d_%H%M%S')
    backup=OUTPUT.with_name(f'{OUTPUT.stem}_preserved_{stamp}{OUTPUT.suffix}')
    if backup.exists(): raise FileExistsError(f'Preserving existing notebook/backup: {backup}')
    import shutil
    shutil.copy2(OUTPUT,backup)
cells=[{'cell_type':'markdown','metadata':{},'source':[
'# DigiFace-1M / Buffalo IResNet50 — Colab GPU one-run handoff\n\n',
'**Trạng thái ban đầu:** `READY_FOR_GPU_EXECUTION`; notebook này chưa được xác minh trên GPU Colab thật.\n\n',
'Trước khi chạy, nhóm phải tự xác nhận quyền xử lý DigiFace trên Colab theo R-UDA và chính sách của trường. Chọn runtime GPU rồi tự đưa code ZIP và dataset ZIP vào `/content`. Notebook xác minh bundle, dữ liệu và Buffalo trước khi huấn luyện; không tự tải dữ liệu, không mount Drive và không upload kết quả. Runtime mới cần người dùng đưa lại hai ZIP và resume ZIP đã tự lưu nếu muốn tiếp tục.\n'
]}]
for name,title in STAGES:
 p=CELL_ROOT/name
 if not p.is_file(): raise FileNotFoundError(p)
 text=p.read_text(encoding='utf-8')
 compile(text,str(p),'exec')
 cells.append({'cell_type':'code','execution_count':None,'metadata':{'stage':title},'outputs':[],'source':text.splitlines(keepends=True)})
notebook={'cells':cells,'metadata':{'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},
 'language_info':{'name':'python','version':'3'}},'nbformat':4,'nbformat_minor':5}
OUTPUT.write_text(json.dumps(notebook,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')
print(json.dumps({'state':'NOTEBOOK_CREATED','path':str(OUTPUT),'preserved_prior':str(backup) if backup else None,'total_cells':len(cells),'code_cells':len(STAGES),'bytes':OUTPUT.stat().st_size},ensure_ascii=False,indent=2))
