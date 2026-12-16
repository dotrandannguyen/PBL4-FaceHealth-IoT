# Cell 2 — Check/install Colab dependencies without replacing Torch; inspect CUDA/VRAM/storage.
import json, subprocess, sys, time, uuid
import torch
if sys.version_info < (3,10) or sys.version_info >= (3,14):
    raise RuntimeError(f'Python {platform.python_version()} is outside the configured support range 3.10–3.13.')
if not torch.cuda.is_available():
    raise RuntimeError('CUDA unavailable. Select Runtime → Change runtime type → GPU; training stops before allocating a model.')
GPU_NAME=torch.cuda.get_device_name(0)
GPU_TOTAL_GIB=torch.cuda.get_device_properties(0).total_memory/1024**3
GPU_FREE_GIB=torch.cuda.mem_get_info(0)[0]/1024**3
TORCH_VERSION_BEFORE=torch.__version__

def run_command(label,args,cwd=PROJECT_ROOT):
    safe=re.sub(r'[^A-Za-z0-9_-]+','_',label)
    log_root=PROJECT_ROOT/'results/logs/colab_autofix'/RUN_ID; log_root.mkdir(parents=True,exist_ok=True)
    tag=safe+'_'+uuid.uuid4().hex[:8]
    stdout_path=log_root/(tag+'.stdout.txt'); stderr_path=log_root/(tag+'.stderr.txt')
    proc=subprocess.run([str(x) for x in args],cwd=Path(cwd),capture_output=True,text=True,encoding='utf-8',errors='replace')
    stdout_path.write_text(proc.stdout,encoding='utf-8'); stderr_path.write_text(proc.stderr,encoding='utf-8')
    print(f'[{label}] cwd={cwd} returncode={proc.returncode} argv={list(map(str,args))}')
    if proc.stdout: print('[stdout]\n'+proc.stdout)
    if proc.stderr: print('[stderr]\n'+proc.stderr)
    print('diagnostic logs:',stdout_path,stderr_path)
    if proc.returncode: raise RuntimeError(f'{label} failed ({proc.returncode}), cwd={cwd}, argv={list(map(str,args))}\nFULL STDOUT:\n{proc.stdout}\nFULL STDERR:\n{proc.stderr}')
    return proc.stdout,proc.stderr

def write_state(**updates):
    ACTIVE_STATE.update(updates); temp=STATE_PATH.with_name(STATE_PATH.name+'.tmp')
    temp.write_text(json.dumps(ACTIVE_STATE,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(temp,STATE_PATH)

pip_cmd=[sys.executable,'-m','pip','install','--disable-pip-version-check','--upgrade-strategy','only-if-needed','-r','requirements-colab.txt']
pip_install=subprocess.run(pip_cmd,cwd=PROJECT_ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
print('Dependency install returncode:',pip_install.returncode,'\n',pip_install.stdout)
if pip_install.returncode:
    repair_cmd=[sys.executable,'-m','pip','install','--disable-pip-version-check','--upgrade','--upgrade-strategy','only-if-needed','-r','requirements-colab.txt']
    repair=subprocess.run(repair_cmd,cwd=PROJECT_ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    print('One bounded dependency repair; stdout:\n',repair.stdout,'\nstderr:\n',repair.stderr)
    if repair.returncode: raise RuntimeError(f'Dependencies failed after bounded repair ({repair.returncode})\nstdout:\n{repair.stdout}\nstderr:\n{repair.stderr}')
check=subprocess.run([sys.executable,'-m','pip','check'],cwd=PROJECT_ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
if check.returncode: raise RuntimeError('pip check found unresolved conflicts:\n'+check.stdout+'\n'+check.stderr)
import numpy, PIL, yaml, onnx, onnxruntime, cv2, matplotlib, scipy, skimage, tqdm
if torch.__version__!=TORCH_VERSION_BEFORE: raise RuntimeError(f'pip unexpectedly changed Torch {TORCH_VERSION_BEFORE} -> {torch.__version__}; recreate runtime.')
if not torch.cuda.is_available(): raise RuntimeError('CUDA became unavailable after installing dependencies.')
GPU_FREE_GIB=torch.cuda.mem_get_info(0)[0]/1024**3; GPU_TOTAL_GIB=torch.cuda.get_device_properties(0).total_memory/1024**3
ENVIRONMENT={'python':platform.python_version(),'torch':torch.__version__,'torch_cuda':torch.version.cuda,'gpu':GPU_NAME,
 'gpu_free_gib':round(GPU_FREE_GIB,2),'gpu_total_gib':round(GPU_TOTAL_GIB,2),'cpu_logical':os.cpu_count(),
 'storage_free_gib':round(shutil.disk_usage(PROJECT_ROOT).free/1024**3,2),'numpy':numpy.__version__,'pillow':PIL.__version__,
 'onnx':onnx.__version__,'onnxruntime':onnxruntime.__version__,'opencv':cv2.__version__,'mixed_precision':'CUDA fp16 + GradScaler'}
ENVIRONMENT_PATH=PROJECT_ROOT/'results/metrics'/f'colab_environment_{RUN_ID}.json'
if ENVIRONMENT_PATH.exists(): raise FileExistsError(f'Preserving existing environment report: {ENVIRONMENT_PATH}')
ENVIRONMENT_PATH.parent.mkdir(parents=True,exist_ok=True); ENVIRONMENT_PATH.write_text(json.dumps(ENVIRONMENT,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(ENVIRONMENT,ensure_ascii=False,indent=2)); write_state(environment_path=str(ENVIRONMENT_PATH),gpu=GPU_NAME)
