import csv,hashlib,json,time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
PROTOCOL=ROOT/'dataset/digiface/independent_test_protocol_p1_seed42_20261128'
OUT=ROOT/'results/independent_test_p1_seed42_20261128_run01'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def readj(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def jsonl(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def dump(p,o):p.write_text(json.dumps(o,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
def writecsv(p,rows,fields=None):
 if not rows:raise ValueError(f'empty CSV: {p}')
 with p.open('x',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields or list(rows[0]),extrasaction='ignore');w.writeheader();w.writerows(rows)
def embed(model,rows,image_root,batch=8,threads=2):
 import onnxruntime as ort
 from src.evaluation.runner import _read_blob
 op=ort.SessionOptions();op.intra_op_num_threads=threads;op.inter_op_num_threads=1;op.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL;op.log_severity_level=3
 op.add_session_config_entry('session.intra_op.allow_spinning','0');op.add_session_config_entry('session.inter_op.allow_spinning','0')
 s=ort.InferenceSession(str(model),sess_options=op,providers=['CPUExecutionProvider']);name=s.get_inputs()[0].name
 result={};fails=[];run_secs=0.;wall=time.perf_counter()
 for start in range(0,len(rows),batch):
  chunk=rows[start:start+batch];blobs=[];valid=[]
  for r in chunk:
   try:
    x=_read_blob(image_root/r['path'],r['processed_sha256'])
    if x.shape!=(1,3,112,112):raise ValueError(f'input shape {x.shape}')
    blobs.append(x);valid.append(r)
   except Exception as e:fails.append({'path':r['path'],'reason':f'{type(e).__name__}:{e}'})
  if not blobs:continue
  x=np.concatenate(blobs).astype(np.float32,copy=False);t=time.perf_counter();y=np.asarray(s.run(None,{name:x})[0],dtype=np.float32);run_secs+=time.perf_counter()-t
  if y.shape!=(len(valid),512) or not np.isfinite(y).all():raise ValueError(f'ONNX bad output for {model.name}: {y.shape}')
  n=np.linalg.norm(y,axis=1,keepdims=True)
  if not np.isfinite(n).all() or np.any(n<=1e-12):raise ValueError('invalid embedding norm')
  for r,v in zip(valid,y/n,strict=True):result[r['path']]=v.astype(np.float32,copy=False)
 return result,{'provider':'CPUExecutionProvider','batch_size':batch,'cpu_threads':threads,'embedding_count':len(result),
  'failure_count':len(fails),'failures':fails,'model_run_seconds':run_secs,
  'embedding_ms_per_image':run_secs*1000/len(result) if result else None,
  'images_per_second':len(result)/run_secs if run_secs else None,'wall_seconds_including_image_io':time.perf_counter()-wall,
  'model_bytes':model.stat().st_size,'model_sha256':sha(model),'input_shape':s.get_inputs()[0].shape,'output_metadata_shape':s.get_outputs()[0].shape}
if OUT.exists():raise FileExistsError(f'Preserving existing evaluation output: {OUT}')
lock=readj(PROTOCOL/'protocol_lock.json');manifest=PROTOCOL/'test_manifest.jsonl'
if lock.get('state')!='LOCKED_BEFORE_TEST_EVALUATION' or lock.get('test_used_for_selection_or_threshold_calibration') is not False:raise ValueError('Test not locked')
if sha(manifest)!=lock['test_manifest_sha256']:raise ValueError('Test manifest changed after lock')
rows=jsonl(manifest)
if len(rows)!=7169 or len({r['identity'] for r in rows if r['role'] in ('gallery','probe')})!=50 or len({r['identity'] for r in rows if r['role']=='unknown_probe'})!=50:raise ValueError('Test row or identity counts mismatch')
for key,m in lock['models'].items():
 p=ROOT/m['path']
 if not p.is_file() or sha(p)!=m['sha256']:raise ValueError(f'Locked model changed: {key}')
from src.evaluation.metrics import evaluate_open_set,UNKNOWN,NO_DECISION
image_root=ROOT/lock['dataset_root'];OUT.mkdir(parents=True,exist_ok=False)
result={'state':'EVALUATED_IDENTITY_HELDOUT_TEST','target_split':'new_unseen_digiface_p1_identities',
 'protocol_lock_sha256':sha(PROTOCOL/'protocol_lock.json'),'manifest_sha256':lock['test_manifest_sha256'],
 'test_used_for_selection':False,'thresholds_recalibrated_on_test':False,
 'dataset':{'known_identity_count':50,'unknown_identity_count':50,'gallery_count':sum(x['role']=='gallery' for x in rows),
  'known_probe_count':sum(x['role']=='probe' for x in rows),'unknown_probe_count':sum(x['role']=='unknown_probe' for x in rows),
  'manifest_images':len(rows),'raw_images':7200,'raw_readable':7200,'aligned_images':7183,'alignment_no_face_skipped':17,'near_duplicate_images_excluded':14},'models':{}}
for key,m in lock['models'].items():
 model=ROOT/m['path'];threshold=float(lock['thresholds_frozen_from_validation'][key])
 emb,timing=embed(model,rows,image_root)
 tic=time.perf_counter();met=evaluate_open_set(rows,emb,threshold);match=time.perf_counter()-tic
 met['unknown_correct_rejection_rate']=met['unknown_correct_rejection_count']/met['unknown_probe_count'] if met['unknown_probe_count'] else None
 met['explicit_known_false_reject_rate']=met['known_false_reject_count']/met['known_probe_count'] if met['known_probe_count'] else None
 met['operational_known_no_accept_rate']=(met['known_false_reject_count']+sum(p['truth']!=UNKNOWN and p['prediction']==NO_DECISION for p in met['predictions']))/met['known_probe_count'] if met['known_probe_count'] else None
 met['known_denominator']=met['known_probe_count'];met['unknown_denominator']=met['unknown_probe_count']
 result['models'][key]={'threshold':threshold,'threshold_source':'final Validation, locked before Test','metrics':met,'timing':timing,
  'matching_seconds':match,'matching_ms_per_probe':match*1000/met['probe_count'] if met['probe_count'] else None,
  'onnx_path':m['path'],'onnx_sha256':m['sha256'],'onnx_bytes':m['bytes']}
 writecsv(OUT/f'predictions_{key}.csv',met['predictions'],['path','truth','prediction','best_identity','best_similarity'])
 classes=sorted({r['identity'] for r in rows if r['role'] in ('gallery','probe')})+[UNKNOWN,NO_DECISION]
 counts=Counter((p['truth'],p['prediction']) for p in met['predictions']); matrix=[]
 for truth in classes[:-1]+[UNKNOWN]:
  row={'truth':truth};row.update({pred:counts[(truth,pred)] for pred in classes});matrix.append(row)
 writecsv(OUT/f'confusion_matrix_{key}.csv',matrix,['truth',*classes])
summary=[]
for key,m in result['models'].items():
 x=m['metrics'];summary.append({'model':key,'threshold':m['threshold'],'open_set_accuracy':x['open_set_identification_accuracy'],
  'known_accuracy':x['known_identification_accuracy'],'unknown_rejection':x['unknown_correct_rejection_rate'],'FAR':x['unknown_false_accept_rate'],
  'FRR':x['known_false_reject_rate'],'misidentification':x['known_identity_misidentification_rate'],'macro_f1':x['classification_metrics']['macro_f1'],
  'no_decision_count':x['no_decision_count'],'embedding_ms_per_image':m['timing']['embedding_ms_per_image'],
  'matching_ms_per_probe':m['matching_ms_per_probe'],'onnx_bytes':m['onnx_bytes'],'onnx_sha256':m['onnx_sha256']})
writecsv(OUT/'model_comparison.csv',summary)
result['runtime']={'device':'CPU','provider':'CPUExecutionProvider','batch_size':8,'cpu_threads':2,'evaluated_utc':datetime.now(timezone.utc).isoformat()}
dump(OUT/'metrics.json',result)
lines=['# Đánh giá Test DigiFace theo danh tính mới','',
 '- Holdout identity-disjoint từ các thư mục DigiFace P1 chưa từng xuất hiện trong 100 ID cũ. Cùng nguồn/generator, nên đây không phải test độc lập theo domain và không chứng minh hiệu quả trên người thật.',
 '- Hai ONNX và hai threshold được hash/khóa trước khi đánh giá; test không dùng để lựa chọn hay calibration. Mỗi model tự tạo embedding cho gallery riêng.','',
 f"- ID known/unknown: 50/50; gallery {result['dataset']['gallery_count']}; known probes {result['dataset']['known_probe_count']}; unknown probes {result['dataset']['unknown_probe_count']}; manifest {len(rows)} ảnh.",
 '- 7.200 ảnh raw; 7.183 căn chỉnh 112x112; 17 no-face bỏ khỏi test manifest; 14 ảnh near-duplicate bị loại khỏi manifest, không xóa tệp.','',
 '| Model | threshold (Validation) | Open-set acc | Known acc | Unknown reject | FAR | FRR | Mis-ID | Macro-F1 | no-decision | ms/embed | ms/match | model bytes |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
for r in summary:
 pct=lambda z:'N/A' if z is None else f"{z*100:.3f}%"
 lines.append(f"| {r['model']} | {r['threshold']:.8f} | {pct(r['open_set_accuracy'])} | {pct(r['known_accuracy'])} | {pct(r['unknown_rejection'])} | {pct(r['FAR'])} | {pct(r['FRR'])} | {pct(r['misidentification'])} | {pct(r['macro_f1'])} | {r['no_decision_count']} | {r['embedding_ms_per_image']:.3f} | {r['matching_ms_per_probe']:.3f} | {r['onnx_bytes']} |")
lines += ['', '## Định nghĩa mẫu số','', '- Known accuracy: đúng danh tính / mọi known probe. Open-set accuracy: (known đúng + unknown bị từ chối đúng) / toàn bộ probes.', '- FAR: unknown bị nhận vào gallery / toàn bộ unknown probes. FRR: known bị từ chối UNKNOWN / toàn bộ known probes. Nhầm danh tính: known được chấp nhận sai / toàn bộ known probes.', '- Lỗi trích xuất được tính NO_DECISION, không đổi thành UNKNOWN; báo riêng. Macro-F1 là trung bình đều trên 50 known lớp và lớp UNKNOWN.',
 '- Ngưỡng được calibrate trên validation với gallery 5 known identities; test dùng 50 identities trong gallery. Threshold giữ nguyên theo yêu cầu, do đó FAR cũng phản ánh độ khó tăng khi gallery lớn.',
 '- Latency đo trên CPU local, ONNX Runtime, batch 8, 2 threads; không đại diện latency production/camera.', '']
(OUT/'independent_test_report.md').write_text('\n'.join(lines),encoding='utf-8')
hashes={p.name:sha(p) for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='artifact_sha256.json'};dump(OUT/'artifact_sha256.json',hashes)
print(json.dumps({'state':result['state'],'run_dir':str(OUT),'dataset':result['dataset'],'models':summary,'artifacts':sorted(hashes)},ensure_ascii=False,indent=2))
