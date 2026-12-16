# Cell 10 — Generate the final Vietnamese report and create the verified result ZIP.
import json, sys
args=[sys.executable,'scripts/finalize_gpu_handoff.py','--run-id',RUN_ID,
 '--train-config',str(TRAIN_CONFIG),'--evaluation-config',str(EVAL_CONFIG),
 '--training-summary',str(TRAIN_SUMMARY_PATH),'--comparison-json',str(COMPARISON_JSON),
 '--comparison-csv',str(COMPARISON_CSV),'--export-report',str(EXPORT_REPORT),
 '--parity-report',str(PARITY_REPORT),'--test-state',TEST_STATE,'--test-reason',TEST_REASON,
 '--dataset-audit',str(DATA_AUDIT_PATH),'--selection-decision',str(SELECTION_DECISION_PATH)]
if TEST_RESULT_PATH is not None: args.extend(['--test-json',str(TEST_RESULT_PATH)])
final_stdout,final_stderr=run_command('finalize_gpu_handoff',args,cwd=PROJECT_ROOT)
HANDOFF=json.loads(final_stdout)
if HANDOFF.get('state')!='GPU_HANDOFF_READY' or not Path(HANDOFF.get('zip_path','')).is_file(): raise RuntimeError('Finalizer did not create a validated result ZIP.')
HANDOFF_ZIP=Path(HANDOFF['zip_path']).resolve()
print(json.dumps(HANDOFF,ensure_ascii=False,indent=2))
write_state(handoff_zip=str(HANDOFF_ZIP),handoff_sha256=HANDOFF['zip_sha256'],handoff_state='GPU_TRAINING_COMPLETE')
