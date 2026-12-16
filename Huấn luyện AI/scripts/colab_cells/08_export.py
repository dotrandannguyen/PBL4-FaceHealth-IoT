# Cell 8 — Export selected backbone only; validate output contract and real-image PyTorch/ONNX parity.
import json, sys
from src.utils.io import sha256_file
EXPORT_REPORT=PROJECT_ROOT/eval_cfg['export_report']; ONNX_PATH=PROJECT_ROOT/eval_cfg['finetuned_onnx']
PARITY_REPORT=PROJECT_ROOT/f'reports/digiface_colab_real_image_parity_{RUN_ID}.json'
for path in (EXPORT_REPORT,ONNX_PATH,PARITY_REPORT):
    if Path(path).exists(): raise FileExistsError(f'Preserving existing export artifact: {path}')
run_command('export_finetuned_onnx',[sys.executable,'scripts/export_onnx.py','--checkpoint',str(SELECTED_CHECKPOINT),
 '--output',str(ONNX_PATH),'--report',str(EXPORT_REPORT),'--device','cpu'],cwd=PROJECT_ROOT)
run_command('verify_real_image_onnx_parity',[sys.executable,'scripts/verify_onnx_real_images.py','--checkpoint',str(SELECTED_CHECKPOINT),
 '--onnx',str(ONNX_PATH),'--manifest','dataset/digiface/splits/validation.jsonl','--image-root','dataset/digiface/processed_320',
 '--output',str(PARITY_REPORT),'--samples','6'],cwd=PROJECT_ROOT)
export_result=json.loads(EXPORT_REPORT.read_text(encoding='utf-8')); parity_result=json.loads(PARITY_REPORT.read_text(encoding='utf-8'))
if export_result.get('state')!='ONNX_EXPORT_VERIFIED' or parity_result.get('state')!='REAL_IMAGE_ONNX_PARITY_VERIFIED': raise RuntimeError('ONNX export/parity not verified; preserve checkpoint and stop dependent evaluation.')
if parity_result.get('checkpoint_sha256')!=sha256_file(SELECTED_CHECKPOINT): raise ValueError('Parity report references another checkpoint.')
print({'onnx':str(ONNX_PATH),'sha256':sha256_file(ONNX_PATH),'output_shape':export_result.get('output_shape'),
 'real_validation_samples':parity_result.get('sample_count'),'checks':parity_result.get('checks')})
write_state(onnx_path=str(ONNX_PATH),export_report=str(EXPORT_REPORT),parity_report=str(PARITY_REPORT))
