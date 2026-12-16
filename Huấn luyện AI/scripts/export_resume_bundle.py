from __future__ import annotations

import argparse
import hashlib
import json
import os
import zipfile
from pathlib import Path

import torch

ROOT=Path(__file__).resolve().parents[1]

def _inside(path):
    path=Path(path).resolve()
    if ROOT.resolve() not in path.parents:
        raise ValueError(f"Resume artifact must stay inside this project: {path}")
    if not path.is_file(): raise FileNotFoundError(path)
    return path

def _sha(path):
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()

def export_resume_bundle(latest_path,best_path,train_config_path,output_path):
    latest_path=_inside(latest_path);best_path=_inside(best_path);train_config_path=_inside(train_config_path)
    output=Path(output_path).resolve()
    if ROOT.resolve() not in output.parents: raise ValueError("Resume ZIP must stay inside this training project")
    if output.exists(): raise FileExistsError(f"Preserving existing resume ZIP: {output}")
    latest=torch.load(latest_path,map_location="cpu",weights_only=False)
    best=torch.load(best_path,map_location="cpu",weights_only=False)
    from src.training.train import validate_resume_best_payload
    validate_resume_best_payload(latest,best,latest.get("source_onnx_sha256"),
        latest.get("identity_to_index"),latest.get("training_data_manifest_sha256"))
    records={
        "resume/checkpoints/latest.pt":latest_path,
        "resume/checkpoints/best.pt":best_path,
        "resume/configs/train.yaml":train_config_path,
    }
    manifest={"bundle_type":"GPU_RESUME_CHECKPOINTS","project":"PBL4_ArcFace_Training",
        "run_id":latest.get("experiment_run_id") or latest.get("run_id"),
        "training_epoch_latest":int(latest["epoch"]),"validation_selected_epoch":int(best["epoch"]),
        "source_buffalo_sha256":latest.get("source_onnx_sha256"),
        "training_data_manifest_sha256":latest.get("training_data_manifest_sha256"),
        "files":[{"path":name,"bytes":path.stat().st_size,"sha256":_sha(path)}
                  for name,path in sorted(records.items())],
        "automatic_upload":False,"dataset_images_included":False}
    output.parent.mkdir(parents=True,exist_ok=True)
    temporary=output.with_name("."+output.name+".staging")
    try:
        if temporary.exists(): raise FileExistsError(f"Preserving temporary ZIP path: {temporary}")
        with zipfile.ZipFile(temporary,"x",allowZip64=True,compression=zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
            for name,path in sorted(records.items()):
                method=zipfile.ZIP_STORED if path.suffix.lower()==".pt" else zipfile.ZIP_DEFLATED
                archive.write(path,name,compress_type=method)
            archive.writestr("GPU_RESUME_MANIFEST.json",json.dumps(manifest,indent=2,ensure_ascii=False))
        with zipfile.ZipFile(temporary,"r") as archive:
            bad=archive.testzip()
            if bad: raise ValueError(f"Resume ZIP CRC failure: {bad}")
        if output.exists(): raise FileExistsError(output)
        os.replace(temporary,output)
    except Exception:
        if temporary.exists(): temporary.unlink()
        raise
    return {"state":"GPU_RESUME_BUNDLE_READY","path":str(output),"bytes":output.stat().st_size,
            "sha256":_sha(output),"latest_epoch":int(latest["epoch"]),
            "best_epoch":int(best["epoch"]),"automatic_upload":False}

def main():
    parser=argparse.ArgumentParser(description="Package verified best/latest checkpoints for manual resume after a Colab reset")
    parser.add_argument("--latest",required=True,type=Path);parser.add_argument("--best",required=True,type=Path)
    parser.add_argument("--train-config",required=True,type=Path);parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    result=export_resume_bundle(args.latest,args.best,args.train_config,args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0
if __name__=="__main__": raise SystemExit(main())
