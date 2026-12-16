from __future__ import annotations
import argparse
import builtins
import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
NOTEBOOK=ROOT/'notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb'
CODE_ZIP=ROOT/'results/colab_bundles/pbl4_arcface_code_gpu_autofix_v5.zip'
DATA_ZIP=ROOT/'results/colab_bundles/digiface_aligned_dataset_final_review3_20261124.zip'
ACK='I_CONFIRM_CLOUD_PROCESSING_IS_APPROVED_UNDER_R_UDA'

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def simulate(code_zip=CODE_ZIP,data_zip=DATA_ZIP):
    for path in (NOTEBOOK,code_zip,data_zip):
        if not Path(path).is_file(): raise FileNotFoundError(path)
    notebook=json.loads(NOTEBOOK.read_text(encoding='utf-8'))
    code_cells=[c for c in notebook['cells'] if c['cell_type']=='code']
    if len(code_cells)!=11: raise ValueError(f'Expected 11 notebook stages, got {len(code_cells)}')
    bootstrap=''.join(code_cells[0]['source'])
    original_env=os.environ.get('PBL4_COLAB_CONTENT_ROOT')
    original_cwd=Path.cwd()
    try:
        with tempfile.TemporaryDirectory(prefix='pbl4_clean_colab_sim_') as temporary:
            content=Path(temporary).resolve()
            shutil.copyfile(code_zip,content/Path(code_zip).name)
            shutil.copyfile(data_zip,content/Path(data_zip).name)
            if (content/'PBL4_ArcFace_Training').exists(): raise AssertionError('Simulation /content was not clean.')
            os.environ['PBL4_COLAB_CONTENT_ROOT']=str(content)
            namespace={'__name__':'__pbl4_colab_bootstrap_simulation__'}
            from unittest.mock import patch
            try:
                with patch.object(builtins,'input',return_value=ACK):
                    exec(compile(bootstrap,str(NOTEBOOK)+':cell1','exec'),namespace)
                namespace['_simulation_bootstrap_cwd']=str(Path.cwd().resolve())
            finally:
                os.chdir(original_cwd)
            project=Path(namespace['PROJECT_ROOT']).resolve()
            if project.parent!=content or project.name!='PBL4_ArcFace_Training': raise AssertionError(f'Unexpected root: {project}')
            if not namespace.get('CLOUD_PROCESSING_APPROVED') or not namespace.get('RUN_ID'): raise AssertionError('Bootstrap gate/RUN_ID not initialized.')
            bootstrap_cwd=Path(namespace['_simulation_bootstrap_cwd']).resolve()
            if bootstrap_cwd!=project: raise AssertionError(f'Working directory wrong: {bootstrap_cwd}, expected {project}')
            for relative in ('scripts/verify_weights.py','scripts/train.py','configs/train_digiface_gpu.yaml',
                'models/original/buffalo_l/w600k_r50.onnx','dataset/digiface/processed_320/manifest.jsonl',
                'dataset/digiface/splits/train.jsonl','notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb'):
                if not (project/relative).is_file(): raise FileNotFoundError(f'Extracted project lacks {relative}')
            audit=json.loads((project/'reports/digiface_ruda_acceptance.json').read_text(encoding='utf-8'))
            if 'user-provided' not in str(audit.get('record_type','')).lower(): raise ValueError('Extracted R-UDA record missing.')
            result={'state':'CLEAN_BOOTSTRAP_SIMULATION_PASS','runtime':'local isolated tempdir; not Colab',
              'clean_content_root_before_extraction':True,'code_zip_sha256':sha256(code_zip),'dataset_zip_sha256':sha256(data_zip),
              'extracted_project_root':str(project),'run_id_initialized':namespace['RUN_ID'],
              'cwd_observed_immediately_after_bootstrap':str(bootstrap_cwd),'working_directory_matches_project':True,'manifest_sha_crc_and_required_file_checks':'PASS',
              'cloud_transfer_performed':False,'cloud_permission_inferred':False,'temporary_content_removed_on_exit':True}
        return result
    finally:
        if original_env is None: os.environ.pop('PBL4_COLAB_CONTENT_ROOT',None)
        else: os.environ['PBL4_COLAB_CONTENT_ROOT']=original_env

def main():
    parser=argparse.ArgumentParser(description='Simulate a clean Colab /content bootstrap locally; never uploads data.')
    parser.add_argument('--code-zip',type=Path,default=CODE_ZIP)
    parser.add_argument('--dataset-zip',type=Path,default=DATA_ZIP)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(); result=simulate(args.code_zip,args.dataset_zip)
    if args.output:
        output=args.output if args.output.is_absolute() else ROOT/args.output
        output=output.resolve()
        if ROOT.resolve() not in output.parents: raise ValueError('Simulation output must stay in the training project.')
        if output.exists(): raise FileExistsError(f'Preserving existing simulation result: {output}')
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        result['report_path']=str(output)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
