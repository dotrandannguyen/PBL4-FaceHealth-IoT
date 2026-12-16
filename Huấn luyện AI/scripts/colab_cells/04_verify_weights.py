# Cell 4 — Re-run the real Buffalo verifier from the project root with explicit model/output paths.
import json
COMPATIBILITY_PATH=PROJECT_ROOT/'reports/02_weight_compatibility.json'
compatibility=json.loads(COMPATIBILITY_PATH.read_text(encoding='utf-8'))
ORIGINAL_WEIGHTS=PROJECT_ROOT/'models/original/buffalo_l/w600k_r50.onnx'
if not ORIGINAL_WEIGHTS.is_file(): raise FileNotFoundError(f'Buffalo model is missing: {ORIGINAL_WEIGHTS}')
WEIGHT_REPORT=PROJECT_ROOT/'results/metrics'/f'colab_weight_reverify_{RUN_ID}_{uuid.uuid4().hex[:6]}.json'
weight_stdout,weight_stderr=run_command('verify_buffalo_weights',
 [sys.executable,'scripts/verify_weights.py','--weights',str(ORIGINAL_WEIGHTS),'--output',str(WEIGHT_REPORT)],cwd=PROJECT_ROOT)
weight_result=json.loads(WEIGHT_REPORT.read_text(encoding='utf-8'))
if weight_result.get('state')!='VERIFIED': raise RuntimeError('Buffalo verification is not VERIFIED; training remains blocked.')
if weight_result.get('mapping',{}).get('mapped_initializers')!=237 or weight_result.get('mapping',{}).get('onnx_initializers')!=237: raise ValueError('Buffalo mapping is not 237/237.')
if weight_result.get('model_graph',{}).get('outputs',[{}])[0].get('shape')!=[1,512]: raise ValueError('Buffalo output is not 512D.')
if weight_result.get('weights_sha256')!=compatibility.get('weights_sha256'): raise ValueError('Current ONNX hash differs from accepted compatibility report.')
print('Buffalo weights VERIFIED:',weight_result['weights_sha256']); print(json.dumps(weight_result['parity'],indent=2))
write_state(weight_verification_report=str(WEIGHT_REPORT),buffalo_sha256=weight_result['weights_sha256'])
