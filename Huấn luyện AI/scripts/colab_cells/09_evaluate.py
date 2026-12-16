# Cell 9 — Compare both ONNX models on Validation, choose by Validation, then freeze before optional old-test probe.
import json, math, sys, yaml
from src.utils.io import sha256_file
EVAL_CONFIG=Path(EVAL_CONFIG).resolve(); eval_cfg=load_yaml(EVAL_CONFIG)
eval_cfg.update({'device':'cpu','batch_size':8,'finetuned_checkpoint':str(SELECTED_CHECKPOINT.relative_to(PROJECT_ROOT)),
 'original_onnx':'models/original/buffalo_l/w600k_r50.onnx','finetuned_onnx':str(ONNX_PATH.relative_to(PROJECT_ROOT)),
 'results_dir':f'results/comparisons/digiface_colab/{RUN_ID}','chart_dir':f'results/charts/digiface_colab/{RUN_ID}/comparison',
 'test_lock':f'results/metrics/digiface_colab/{RUN_ID}/test_selection.lock.json',
 'train_config':str(Path(TRAIN_CONFIG).resolve().relative_to(PROJECT_ROOT)),
 'export_report':str(Path(EXPORT_REPORT).resolve().relative_to(PROJECT_ROOT))})
EVAL_RUN_ID=RUN_ID+'_validation'; comparison_dir=PROJECT_ROOT/eval_cfg['results_dir']
COMPARISON_JSON=comparison_dir/f'validation_{EVAL_RUN_ID}_comparison.json'; COMPARISON_CSV=comparison_dir/f'validation_{EVAL_RUN_ID}_comparison.csv'
CHART_ROOT=PROJECT_ROOT/eval_cfg['chart_dir']/EVAL_RUN_ID
if COMPARISON_JSON.exists() or COMPARISON_CSV.exists() or CHART_ROOT.exists(): raise FileExistsError('Preserving prior validation comparison; refusing overwrite.')
SELECTION_DECISION_PATH=comparison_dir/f'model_selection_{RUN_ID}.json'
eval_cfg['validation_comparison']=str(COMPARISON_JSON.relative_to(PROJECT_ROOT)); eval_cfg['selection_decision']=str(SELECTION_DECISION_PATH.relative_to(PROJECT_ROOT))
EVAL_CONFIG.write_text(yaml.safe_dump(eval_cfg,sort_keys=False),encoding='utf-8')
run_command('validation_comparison',[sys.executable,'scripts/evaluate.py','--config',str(EVAL_CONFIG),'--split','validation','--run-id',EVAL_RUN_ID],cwd=PROJECT_ROOT)
if not COMPARISON_JSON.is_file() or not COMPARISON_CSV.is_file() or not list(CHART_ROOT.glob('*.png')): raise FileNotFoundError('Validation metrics or charts missing.')
comparison=json.loads(COMPARISON_JSON.read_text(encoding='utf-8'))
if comparison.get('state')!='EVALUATED' or comparison.get('target_split')!='validation' or comparison.get('threshold_calibrated_on')!='validation only' or comparison.get('test_used_for_selection') is not False: raise ValueError('Validation provenance invalid.')
models=comparison.get('models',{})
if not {'buffalo_original','buffalo_finetuned'}<=set(models): raise ValueError('Comparison lacks both Buffalo models.')
def score(item):
    metric=item['target_metrics']; vals=[metric.get('open_set_identification_accuracy'),metric.get('unknown_false_accept_rate'),metric.get('known_identity_misidentification_rate')]
    if metric.get('probe_count',0)<=0 or any(v is None or not math.isfinite(float(v)) for v in vals): raise ValueError('Missing/non-finite validation metrics; cannot select model.')
    return float(vals[0]),-float(vals[1]),-float(vals[2])
score_original=score(models['buffalo_original']); score_finetuned=score(models['buffalo_finetuned'])
selected='buffalo_finetuned' if score_finetuned>score_original else 'buffalo_original'
selection_decision={'state':'MODEL_SELECTION_FROZEN','run_id':RUN_ID,'selected_model':selected,
 'selection_rule':'maximize open-set identification accuracy at per-model validation-calibrated FAR; tie-break lower validation FAR then lower known misidentification; exact tie selects pretrained Buffalo',
 'buffalo_original_validation_score':score_original,'buffalo_finetuned_validation_score':score_finetuned,
 'validation_comparison_sha256':sha256_file(COMPARISON_JSON),
 'thresholds':{n:models[n]['validation_threshold'] for n in ('buffalo_original','buffalo_finetuned')},
 'probe_counts':{n:models[n]['target_metrics']['probe_count'] for n in ('buffalo_original','buffalo_finetuned')},
 'test_used_for_selection':False,'test_protocol':'previously viewed DigiFace exploratory test; not a final independent test'}
if SELECTION_DECISION_PATH.exists(): raise FileExistsError(f'Preserving prior model selection: {SELECTION_DECISION_PATH}')
SELECTION_DECISION_PATH.write_text(json.dumps(selection_decision,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
EVAL_CONFIG.write_text(yaml.safe_dump(eval_cfg,sort_keys=False),encoding='utf-8')
print(json.dumps({'selected_model':selected,'score_original':score_original,'score_finetuned':score_finetuned,
 'thresholds':selection_decision['thresholds'],'probe_counts':selection_decision['probe_counts']},ensure_ascii=False,indent=2))
TEST_STATE='SKIPPED'; TEST_RESULT_PATH=None; TEST_REASON='Người chạy bỏ qua tập DigiFace đã xem; chưa có test cuối độc lập.'
answer=input('Sau khi khóa validation, gõ LOCK_VALIDATION_AND_RUN_EXPLORATORY_TEST để chạy test DigiFace đã xem (chỉ thăm dò); Enter để bỏ qua: ').strip()
if answer=='LOCK_VALIDATION_AND_RUN_EXPLORATORY_TEST':
    lock_path=PROJECT_ROOT/eval_cfg['test_lock']
    try:
        run_command('freeze_model_selection',[sys.executable,'scripts/freeze_selection.py','--train-config',str(TRAIN_CONFIG),
          '--evaluation-config',str(EVAL_CONFIG),'--checkpoint',str(SELECTED_CHECKPOINT),'--lock',str(lock_path),
          '--export-report',str(EXPORT_REPORT),'--validation-comparison',str(COMPARISON_JSON),
          '--selection-decision',str(SELECTION_DECISION_PATH)],cwd=PROJECT_ROOT)
        lock=json.loads(lock_path.read_text(encoding='utf-8'))
        if lock.get('state')!='FROZEN_FOR_FINAL_TEST' or not {'validation_comparison','selection_decision'}<=set(lock.get('sha256',{})): raise PermissionError('Lock did not freeze validation/selection files.')
    except Exception as exc:
        TEST_STATE='BLOCKED'; TEST_REASON=f'Test lock failed; test was not opened: {exc}'; print(TEST_REASON)
    else:
        test_id=RUN_ID+'_exploratory_test'; TEST_RESULT_PATH=comparison_dir/f'test_{test_id}_comparison.json'
        if TEST_RESULT_PATH.exists(): raise FileExistsError(f'Preserving exploratory test result: {TEST_RESULT_PATH}')
        try:
            run_command('locked_exploratory_test',[sys.executable,'scripts/evaluate.py','--config',str(EVAL_CONFIG),'--split','test','--run-id',test_id],cwd=PROJECT_ROOT)
            if not TEST_RESULT_PATH.is_file(): raise FileNotFoundError('Test command returned 0 but result JSON missing.')
            result=json.loads(TEST_RESULT_PATH.read_text(encoding='utf-8'))
            if result.get('target_split')!='test': raise ValueError('Wrong test split in result.')
            TEST_STATE='EXPLORATORY'; TEST_REASON='Previously viewed DigiFace test; exploratory only.'
        except Exception as exc:
            TEST_STATE='BLOCKED'; TEST_RESULT_PATH=None; TEST_REASON=f'Locked exploratory test failed: {exc}'; print(TEST_REASON)
        print('Existing DigiFace test is exploratory only; do not use it to tune model.')
else: print('Test remains unopened; selection and thresholds use Validation only.')
write_state(validation_comparison=str(COMPARISON_JSON),selection_decision=str(SELECTION_DECISION_PATH),
 test_state=TEST_STATE,test_result=str(TEST_RESULT_PATH) if TEST_RESULT_PATH else None)
