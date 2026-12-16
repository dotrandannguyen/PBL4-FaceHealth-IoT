# Cell 11 — Download result ZIP, or package verified latest/best for a manual resume after interruption.
from pathlib import Path
import json, sys, uuid
from google.colab import files
if 'HANDOFF_ZIP' in globals() and Path(HANDOFF_ZIP).is_file():
    print('Downloading completed GPU handoff:',HANDOFF_ZIP)
    files.download(str(HANDOFF_ZIP))
else:
    state_path=PROJECT_ROOT/'results/metadata/active_colab_run.json'
    state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.is_file() else {}
    config_path=Path(state.get('active_train_config','')) if state.get('active_train_config') else None
    if not config_path or not config_path.is_file():
        print('No train config/checkpoint found. If runtime reset, manually stage the exact code/data ZIPs and any saved resume ZIP again.')
    else:
        cfg=load_yaml(config_path); checkpoint_dir=PROJECT_ROOT/cfg['checkpoint_dir']
        latest=checkpoint_dir/'latest.pt'; best=checkpoint_dir/'best.pt'
        if latest.is_file() and best.is_file():
            output=PROJECT_ROOT/'results/handoffs'/f'pbl4_arcface_resume_{RUN_ID}_{uuid.uuid4().hex[:6]}.zip'
            output.parent.mkdir(parents=True,exist_ok=True)
            stdout,stderr=run_command('export_resume_bundle',[sys.executable,'scripts/export_resume_bundle.py',
             '--latest',str(latest),'--best',str(best),'--train-config',str(config_path),'--output',str(output)],cwd=PROJECT_ROOT)
            result=json.loads(stdout)
            if result.get('state')!='GPU_RESUME_BUNDLE_READY' or not output.is_file(): raise RuntimeError('Resume bundle verification did not pass; no download started.')
            print('Save the resume ZIP locally before runtime reset:',output)
            files.download(str(output))
        else: print(f'No completed epoch checkpoint pair; no ZIP fabricated. latest={latest.is_file()}, best={best.is_file()}')
print('GPU_TRAINING_COMPLETE is valid only after verified CUDA training, real-data updates, validation, ONNX parity and handoff.')
