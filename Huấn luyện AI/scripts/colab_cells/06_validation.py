# Cell 6 — Validate the selected checkpoint and record real validation evidence.
import json
from src.evaluation.runner import load_finetuned_checkpoint, embed_rows_torch
from src.utils.io import read_jsonl, sha256_file
if not TRAIN_SUMMARY_PATH or not Path(TRAIN_SUMMARY_PATH).is_file(): raise FileNotFoundError('Training summary missing.')
training_summary=json.loads(Path(TRAIN_SUMMARY_PATH).read_text(encoding='utf-8'))
if training_summary.get('training_image_count')!=4309 or not str(training_summary.get('device_used','')).startswith('cuda'): raise ValueError('Not a complete 4,309-image CUDA run.')
if not training_summary.get('history') or training_summary.get('selected_epoch') is None or not training_summary.get('selected_validation_metrics'): raise ValueError('No validation-selected epoch/metrics.')
best_path=Path(training_summary['checkpoint_best']).resolve(); latest_path=Path(training_summary['checkpoint_latest']).resolve()
if not best_path.is_file() or not latest_path.is_file(): raise FileNotFoundError('best.pt/latest.pt missing.')
model,checkpoint=load_finetuned_checkpoint(best_path,device='cuda')
validation_rows=read_jsonl(PROJECT_ROOT/'dataset/digiface/splits/validation.jsonl')
embeddings,timing=embed_rows_torch(model,validation_rows[:1],PROJECT_ROOT/'dataset/digiface/processed_320',device='cuda',batch_size=1)
if len(embeddings)!=1: raise ValueError('Real validation crop did not produce an embedding.')
vector=next(iter(embeddings.values()))
if tuple(vector.shape)!=(512,) or not torch.isfinite(torch.as_tensor(vector)).all(): raise ValueError(f'Expected finite real-image embedding [512], got {vector.shape}.')
if int(checkpoint.get('epoch',-1))!=int(training_summary['selected_epoch']): raise ValueError('best.pt epoch is not the validation-selected epoch.')
CHECKPOINT_SELECTION_PATH=PROJECT_ROOT/'results/comparisons/digiface_colab'/RUN_ID/f'checkpoint_selection_{RUN_ID}.json'
CHECKPOINT_SELECTION_PATH.parent.mkdir(parents=True,exist_ok=True)
checkpoint_selection={'state':'CHECKPOINT_SELECTED_ON_VALIDATION','run_id':RUN_ID,'selected_epoch':int(training_summary['selected_epoch']),
 'criterion':'maximum validation macro-F1 at configured validation-calibrated FAR threshold; retain earlier best on ties',
 'selected_validation_metrics':training_summary['selected_validation_metrics'],'checkpoint_sha256':sha256_file(best_path),
 'checkpoint_path':str(best_path),'optimizer_steps':training_summary['optimizer_steps'],'test_used_for_selection':False}
if CHECKPOINT_SELECTION_PATH.exists(): raise FileExistsError(f'Preserving prior checkpoint selection: {CHECKPOINT_SELECTION_PATH}')
CHECKPOINT_SELECTION_PATH.write_text(json.dumps(checkpoint_selection,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'state':checkpoint_selection['state'],'selected_epoch':checkpoint_selection['selected_epoch'],
 'checkpoint_sha256':checkpoint_selection['checkpoint_sha256'],'real_embedding_shape':list(vector.shape),
 'validation_embedding_timing':timing,'epoch_history':training_summary['history']},ensure_ascii=False,indent=2))
write_state(checkpoint_selection_path=str(CHECKPOINT_SELECTION_PATH),best_checkpoint=str(best_path),latest_checkpoint=str(latest_path))
