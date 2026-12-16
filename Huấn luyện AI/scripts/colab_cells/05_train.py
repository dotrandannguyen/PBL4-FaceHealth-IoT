# Cell 5 — Full 4,309-image ArcFace training, dynamic batch/accumulation and bounded CUDA-OOM resume.
import copy, json, math, re, time, uuid, yaml
from src.config import load_yaml, validate_train_config
BASE_TRAIN=load_yaml(PROJECT_ROOT/'configs/train_digiface_gpu.yaml')
if not torch.cuda.is_available(): raise RuntimeError('CUDA unavailable; no training started.')
if DATA_AUDIT.get('train_images')!=4309 or DATA_AUDIT.get('train_identities')!=60: raise ValueError('Expected full Train: 4,309 images / 60 identities.')
if GPU_FREE_GIB>=24: INITIAL_BATCH=16
elif GPU_FREE_GIB>=14: INITIAL_BATCH=8
elif GPU_FREE_GIB>=8: INITIAL_BATCH=4
elif GPU_FREE_GIB>=5: INITIAL_BATCH=2
else: INITIAL_BATCH=1
TARGET_EFFECTIVE_BATCH=16; MAX_OOM_RETRIES=2; EPOCHS=int(BASE_TRAIN['epochs'])
LEARNING_RATE=float(BASE_TRAIN['learning_rate']); WEIGHT_DECAY=float(BASE_TRAIN['weight_decay'])
TRAIN_RUN_ID=None; TRAIN_CONFIG=None; EVAL_CONFIG=None; TRAIN_SUMMARY_PATH=None; TRAIN_LOG_PATH=None
completed_summary=Path(ACTIVE_STATE.get('training_summary','')) if ACTIVE_STATE.get('training_summary') else None
if completed_summary and completed_summary.is_file():
    candidate=json.loads(completed_summary.read_text(encoding='utf-8'))
    if candidate.get('state')!='FINE_TUNING_COMPLETED' or not str(candidate.get('device_used','')).startswith('cuda'): raise ValueError('Saved training summary is not a completed real CUDA run.')
    training_summary=candidate; TRAIN_SUMMARY_PATH=completed_summary
    TRAIN_CONFIG=Path(ACTIVE_STATE['active_train_config']); EVAL_CONFIG=Path(ACTIVE_STATE['active_evaluation_config'])
    TRAIN_RUN_ID=str(training_summary['run_id']); train_cfg=load_yaml(TRAIN_CONFIG); eval_cfg=load_yaml(EVAL_CONFIG)
    print('Reusing validated completed run after kernel restart:',TRAIN_SUMMARY_PATH)
else:
    previous_config=Path(ACTIVE_STATE.get('active_train_config','')) if ACTIVE_STATE.get('active_train_config') else None
    resume_latest=RESUME_LATEST; resume_best=RESUME_BEST
    attempt=int(ACTIVE_STATE.get('attempt_count',0))+1
    if previous_config and previous_config.is_file():
        old_cfg=load_yaml(previous_config); old_dir=PROJECT_ROOT/old_cfg['checkpoint_dir']
        if (old_dir/'latest.pt').is_file() and (old_dir/'best.pt').is_file():
            resume_latest=old_dir/'latest.pt'; resume_best=old_dir/'best.pt'
            attempt=max(attempt,int(ACTIVE_STATE.get('attempt_count',1))+1)
    if bool(resume_latest)!=bool(resume_best): raise ValueError('Resume requires matching latest.pt and best.pt.')
    batch_size=INITIAL_BATCH; grad_accum=max(1,math.ceil(TARGET_EFFECTIVE_BATCH/batch_size)); target_effective=batch_size*grad_accum
    def create_configs(attempt_no,batch,accum,latest=None,best=None):
        attempt_id=f'{RUN_ID}_a{attempt_no:02d}'
        cfg=copy.deepcopy(BASE_TRAIN)
        cfg.update({'device':'cuda','run_id':attempt_id,'experiment_run_id':RUN_ID,'epochs':EPOCHS,'batch_size':batch,
          'gradient_accumulation_steps':accum,'mixed_precision':True,'learning_rate':LEARNING_RATE,'weight_decay':WEIGHT_DECAY,
          'num_workers':0,'freeze_mode':'partial','train_from':'layer3',
          'checkpoint_dir':f'checkpoints/digiface_colab/{RUN_ID}/attempt_{attempt_no:02d}',
          'log_dir':f'results/logs/digiface_colab/{RUN_ID}/attempt_{attempt_no:02d}',
          'metric_dir':f'results/metrics/digiface_colab/{RUN_ID}/attempt_{attempt_no:02d}',
          'chart_dir':f'results/charts/digiface_colab/{RUN_ID}/attempt_{attempt_no:02d}',
          'resume_from':str(Path(latest).resolve()) if latest else None,
          'resume_best_from':str(Path(best).resolve()) if best else None})
        train_path=PROJECT_ROOT/f'configs/generated_colab/{attempt_id}_train.yaml'
        eval=load_yaml(PROJECT_ROOT/'configs/evaluation_digiface.yaml')
        eval.update({'device':'cpu','batch_size':8,'finetuned_checkpoint':cfg['checkpoint_dir']+'/best.pt',
          'finetuned_onnx':f'models/finetuned/digiface_colab/{RUN_ID}/iresnet50_arcface.onnx',
          'results_dir':f'results/comparisons/digiface_colab/{RUN_ID}',
          'chart_dir':f'results/charts/digiface_colab/{RUN_ID}/comparison',
          'train_config':train_path.relative_to(PROJECT_ROOT).as_posix(),
          'test_lock':f'results/metrics/digiface_colab/{RUN_ID}/test_selection.lock.json',
          'export_report':f'reports/digiface_colab_onnx_export_{RUN_ID}.json',
          'validation_comparison':f'results/comparisons/digiface_colab/{RUN_ID}/validation_{RUN_ID}_validation_comparison.json',
          'selection_decision':f'results/comparisons/digiface_colab/{RUN_ID}/model_selection_{RUN_ID}.json'})
        eval_path=PROJECT_ROOT/f'configs/generated_colab/{attempt_id}_evaluation.yaml'
        for path in (train_path,eval_path):
            if path.exists(): raise FileExistsError(f'Preserving existing config: {path}')
            path.parent.mkdir(parents=True,exist_ok=True)
        validate_train_config(cfg)
        train_path.write_text(yaml.safe_dump(cfg,sort_keys=False),encoding='utf-8')
        eval_path.write_text(yaml.safe_dump(eval,sort_keys=False),encoding='utf-8')
        return attempt_id,train_path,eval_path,cfg,eval
    for retry_index in range(MAX_OOM_RETRIES+1):
        TRAIN_RUN_ID,TRAIN_CONFIG,EVAL_CONFIG,train_cfg,eval_cfg=create_configs(attempt,batch_size,grad_accum,resume_latest,resume_best)
        write_state(active_train_config=str(TRAIN_CONFIG),active_evaluation_config=str(EVAL_CONFIG),attempt_count=attempt,
                    batch_size=batch_size,gradient_accumulation_steps=grad_accum)
        TRAIN_SUMMARY_PATH=PROJECT_ROOT/train_cfg['metric_dir']/f'{TRAIN_RUN_ID}_training.json'
        TRAIN_LOG_PATH=PROJECT_ROOT/'results/logs/colab_autofix'/RUN_ID/f'{TRAIN_RUN_ID}_trainer.log'
        TRAIN_LOG_PATH.parent.mkdir(parents=True,exist_ok=True)
        if TRAIN_LOG_PATH.exists(): raise FileExistsError(f'Preserving existing trainer log: {TRAIN_LOG_PATH}')
        args=[sys.executable,'scripts/train.py','--config',str(TRAIN_CONFIG)]
        print('Training start:',{'cwd':str(PROJECT_ROOT),'argv':args,'gpu':GPU_NAME,'batch':batch_size,
          'accumulation':grad_accum,'effective_batch':batch_size*grad_accum,'epochs':EPOCHS,
          'resume_from':str(resume_latest) if resume_latest else None})
        captured=[]
        with TRAIN_LOG_PATH.open('x',encoding='utf-8') as log:
            proc=subprocess.Popen(args,cwd=PROJECT_ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                  text=True,encoding='utf-8',errors='replace',bufsize=1)
            for line in proc.stdout: print(line,end=''); log.write(line); captured.append(line)
            return_code=proc.wait()
        trainer_text=''.join(captured); print('trainer returncode:',return_code,'log:',TRAIN_LOG_PATH)
        if return_code==0:
            if not TRAIN_SUMMARY_PATH.is_file(): raise FileNotFoundError(f'Trainer returned 0 but summary missing: {TRAIN_SUMMARY_PATH}')
            training_summary=json.loads(TRAIN_SUMMARY_PATH.read_text(encoding='utf-8'))
            if training_summary.get('state')!='FINE_TUNING_COMPLETED' or training_summary.get('device_used')!='cuda': raise RuntimeError('Training did not complete on real CUDA.')
            if training_summary.get('training_image_count')!=4309 or training_summary.get('optimizer_steps',0)<=0: raise ValueError('Full real train images/optimizer steps not proven.')
            if training_summary.get('parameter_change_summary',{}).get('changed_parameter_tensors',0)<=0: raise ValueError('No changed backbone tensors.')
            write_state(training_summary=str(TRAIN_SUMMARY_PATH),training_log=str(TRAIN_LOG_PATH),training_run_id=TRAIN_RUN_ID,
                        attempt_count=attempt,training_status='COMPLETED')
            break
        if 'out of memory' not in trainer_text.lower(): raise RuntimeError(f'Trainer failed ({return_code}); full merged output in {TRAIN_LOG_PATH}:\n{trainer_text}')
        if retry_index>=MAX_OOM_RETRIES or batch_size<=1: raise RuntimeError(f'CUDA OOM after bounded retries; checkpoints/log preserved if written. See {TRAIN_LOG_PATH}\n{trainer_text}')
        prior=PROJECT_ROOT/train_cfg['checkpoint_dir']; latest=prior/'latest.pt'; best=prior/'best.pt'
        if latest.is_file() and best.is_file(): resume_latest,resume_best=latest,best
        torch.cuda.empty_cache(); old=batch_size; batch_size=max(1,batch_size//2)
        grad_accum=max(1,math.ceil(target_effective/batch_size)); attempt+=1
        print(f'CUDA OOM recovery {retry_index+1}/{MAX_OOM_RETRIES}: batch {old}->{batch_size}, accumulation={grad_accum}; stable RUN_ID={RUN_ID}')
    else: raise RuntimeError('Training exited without a successful run.')
print(json.dumps({'run_id':RUN_ID,'trainer_run_id':TRAIN_RUN_ID,'train_images':training_summary['training_image_count'],
 'optimizer_steps':training_summary['optimizer_steps'],'epochs_recorded':len(training_summary.get('history',[])),
 'selected_epoch':training_summary.get('selected_epoch'),'changed_backbone_tensors':training_summary['parameter_change_summary']['changed_parameter_tensors'],
 'batch_size':train_cfg.get('batch_size'),'learning_rate':LEARNING_RATE,'gpu':GPU_NAME},ensure_ascii=False,indent=2))
