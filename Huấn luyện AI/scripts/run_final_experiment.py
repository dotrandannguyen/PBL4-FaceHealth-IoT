from __future__ import annotations
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, time, zipfile
from pathlib import Path
import torch, yaml
ROOT = Path(__file__).resolve().parents[1]

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(4*1024*1024),b""): h.update(b)
    return h.hexdigest()

def readj(path): return json.loads(Path(path).read_text(encoding="utf-8"))

def write_once(path, obj):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    text=json.dumps(obj,ensure_ascii=False,indent=2)+"\n"
    if path.exists():
        if path.read_text(encoding="utf-8")!=text: raise FileExistsError(f"Preserving different artifact: {path}")
    else: path.write_text(text,encoding="utf-8")

def cmd(args, cwd=ROOT, capture=False):
    result=subprocess.run([str(x) for x in args],cwd=cwd,text=True,capture_output=True)
    if result.stdout: print(result.stdout,end="",flush=True)
    if result.stderr: print(result.stderr,file=sys.stderr,end="",flush=True)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")
    return result.stdout if capture else result

def copy_verified(src,dst):
    src,dst=Path(src),Path(dst); dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        if sha(src)!=sha(dst): raise FileExistsError(f"Preserving different artifact: {dst}")
        return
    temp=dst.with_name(dst.name+f".copying-{os.getpid()}")
    if temp.exists(): raise FileExistsError(temp)
    shutil.copy2(src,temp)
    if sha(src)!=sha(temp): raise IOError(f"Hash mismatch copying {src}")
    os.replace(temp,dst)

def verify_dataset(data, split):
    from collections import Counter
    from PIL import Image
    from src.utils.io import read_jsonl
    train,val,test=[read_jsonl(split/f"{n}.jsonl") for n in ("train","validation","test")]
    summary=readj(split/"split_summary.json"); leakage=readj(split/"leakage_report.json")
    if summary.get("identity_overlap") is not False or summary.get("image_path_overlap") is not False or summary.get("exact_hash_overlap") is not False:
        raise ValueError("Split leakage report is not PASS")
    sets=[{str(r["identity"]) for r in rows} for rows in (train,val,test)]
    paths=[{str(r["path"]) for r in rows} for rows in (train,val,test)]
    if any(sets[i]&sets[j] or paths[i]&paths[j] for i in range(3) for j in range(i+1,3)):
        raise ValueError("Identity/path leakage found")
    expected=[(5744,80),(718,10),(720,10)]
    for rows,ids,want in zip((train,val,test),sets,expected):
        if (len(rows),len(ids))!=want: raise ValueError(f"Unexpected split count: {(len(rows),len(ids))} != {want}")
    labels=readj(split/"labels.json")
    if set(labels)!=sets[0] or len(labels)!=80: raise ValueError("Train identity label map mismatch")
    roles={}
    for name,rows,want in (("validation",val,{"gallery":5,"probe":355,"unknown_probe":358}),
                            ("test",test,{"gallery":5,"probe":355,"unknown_probe":360})):
        counts=dict(Counter(r["role"] for r in rows))
        if counts!=want: raise ValueError(f"Unexpected {name} roles: {counts}")
        gallery=[r for r in rows if r["role"]=="gallery"]
        probes=[r for r in rows if r["role"] in ("probe","unknown_probe")]
        if {r["path"] for r in gallery}&{r["path"] for r in probes}: raise ValueError("Gallery/probe image overlap")
        gids={r["identity"] for r in gallery}
        uids={r["identity"] for r in rows if r["role"]=="unknown_probe"}
        if gids&uids: raise ValueError("Unknown identity present in Gallery")
        roles[name]=counts
    for row in train+val:
        path=(data/row["path"]).resolve()
        if data.resolve() not in path.parents or not path.is_file(): raise FileNotFoundError(path)
        if row.get("processed_sha256") and sha(path)!=row["processed_sha256"]: raise ValueError(f"Crop hash mismatch: {path}")
        with Image.open(path) as im:
            if im.size!=(112,112): raise ValueError(f"Crop not 112x112: {path}")
            im.convert("RGB").load()
    return {"state":"DATASET_PREFLIGHT_PASS","aligned_images":7182,"identities":100,
            "train_images":len(train),"train_identities":len(sets[0]),
            "validation_rows":len(val),"validation_identities":len(sets[1]),
            "test_rows_prepared_not_evaluated":len(test),"test_identities":len(sets[2]),
            "roles":roles,"seed":summary.get("seed"),
            "independent_test":leakage.get("new_test_is_independent_final_evidence") is True,
            "test_status":"NOT_ESTABLISHED; DigiFace source/test was previously used/viewed",
            "near_duplicate_scan_truncated":leakage.get("aligned_near_duplicate_scan_truncated")}

def real_smoke(weights, train_manifest, data_root, labels):
    import torch.nn.functional as F
    from src.data.dataset import IdentityImageDataset
    from src.model.arcface import ArcFaceHead
    from src.model.weights import import_buffalo_l_onnx
    from src.training.train import configure_trainable_layers,build_optimizer
    ds=IdentityImageDataset(train_manifest,data_root,labels,augment={})
    samples=[]; seen=set()
    for i,row in enumerate(ds.rows):
        ident=str(row["identity"])
        if ident not in seen: samples.append((i,ident)); seen.add(ident)
        if len(samples)==2: break
    if len(samples)!=2: raise ValueError("Need two Train identities for real-data smoke")
    x=torch.stack([ds[i][0] for i,_ in samples]).cuda()
    y=torch.tensor([labels[ident] for _,ident in samples],device="cuda")
    model,meta=import_buffalo_l_onnx(weights)
    names=configure_trainable_layers(model,"partial","layer4",train_embedding_neck=False)
    if not all(n.startswith("layer4.") for n in names): raise ValueError("Unexpected trainable layer in smoke")
    model.cuda().eval(); head=ArcFaceHead(512,len(labels),64,.5).cuda()
    opt=build_optimizer(model,head,"adamw",1e-5,1e-4,.0005)
    if [g["lr"] for g in opt.param_groups]!=[1e-5,1e-4]: raise ValueError("LR groups mismatch")
    before={n:p.detach().clone() for n,p in model.named_parameters() if p.requires_grad}
    opt.zero_grad(set_to_none=True); emb=model(x)
    loss=F.cross_entropy(head(emb, y),y)
    if emb.shape!=(2,512) or not torch.isfinite(emb).all() or not torch.isfinite(loss): raise ValueError("Smoke forward/loss invalid")
    loss.backward(); grads=[p.grad for p in model.parameters() if p.requires_grad and p.grad is not None]
    if not grads or any(not torch.isfinite(g).all() for g in grads): raise ValueError("Smoke gradient invalid")
    opt.step(); changed=sum(not torch.equal(before[n],p.detach()) for n,p in model.named_parameters() if n in before)
    if changed==0: raise ValueError("Real-data smoke did not update backbone")
    return {"state":"REAL_DATA_BACKPROP_AND_UPDATE_PASS","images":2,"identities":[x[1] for x in samples],
            "embedding_shape":[2,512],"arcface_loss":float(loss.detach()),"changed_tensors":changed,
            "trainable_tensors":len(before),"scope":"layer4 only","mapped_initializers":meta["mapped_initializers"]}
def train_final(run_id, run_root, config_template, data_root, split_root, weights, weight_report):
    summary_path=run_root/"training/final_training_summary.json"
    if summary_path.is_file():
        summary=readj(summary_path); best=Path(summary["checkpoint_best"]); latest=Path(summary["checkpoint_latest"])
        if summary.get("state")!="FINE_TUNING_COMPLETED" or not best.is_file() or not latest.is_file():
            raise ValueError("Existing final training run is incomplete; preserve it and stop for resume review")
        payload=torch.load(best,map_location="cpu",weights_only=False)
        if payload.get("source_onnx_sha256")!=sha(weights): raise ValueError("Completed checkpoint source weight hash mismatch")
        return summary,best
    ckroot=run_root/"checkpoints"; ckroot.mkdir(parents=True,exist_ok=True)
    attempts=sorted(p for p in ckroot.glob("attempt_*") if p.is_dir())
    prev_latest=prev_best=None
    for folder in reversed(attempts):
        lp,bp=folder/"latest.pt",folder/"best.pt"
        if lp.is_file() and bp.is_file():
            try:
                l,b=torch.load(lp,map_location="cpu",weights_only=False),torch.load(bp,map_location="cpu",weights_only=False)
                if l.get("state")=="FINE_TUNING_CHECKPOINT" and b.get("state")=="FINE_TUNING_CHECKPOINT" and l.get("source_onnx_sha256")==sha(weights):
                    prev_latest,prev_best=lp,bp; break
            except (OSError,RuntimeError,EOFError,ValueError) as exc:
                print(f"Preserving but cannot resume {lp}: {exc}")
    next_no=max([int(re.search(r"attempt_(\d+)",p.name).group(1)) for p in attempts]+[0])+1
    cfg0=dict(config_template); effective=int(cfg0["batch_size"])*int(cfg0.get("gradient_accumulation_steps",1))
    retry=0; trroot=run_root/"training"
    while True:
        attempt=f"attempt_{next_no:02d}"; out=ckroot/attempt; out.mkdir(parents=True,exist_ok=False)
        subrun=f"{run_id}_{attempt}"; cfg=dict(cfg0)
        cfg.update({"dataset_root":str(data_root),"split_root":str(split_root),
            "original_weights":str(weights),"compatibility_report":str(weight_report),
            "checkpoint_dir":str(out),"log_dir":str(trroot/"logs"/attempt),
            "metric_dir":str(trroot/"metrics"/attempt),"chart_dir":str(trroot/"charts"/attempt),
            "run_id":subrun,"experiment_run_id":run_id,"device":"cuda",
            "model_selection_policy":"far_first",
            "resume_from":str(prev_latest) if prev_latest else None,
            "resume_best_from":str(prev_best) if prev_best else None})
        cfg_path=ROOT/"configs/final"/f"runtime_{subrun}.yaml"
        cfg_text=yaml.safe_dump(cfg,sort_keys=False,allow_unicode=True)
        if cfg_path.exists() and cfg_path.read_text(encoding="utf-8-sig")!=cfg_text: raise FileExistsError(cfg_path)
        if not cfg_path.exists(): cfg_path.write_text(cfg_text,encoding="utf-8")
        log=trroot/"logs"/f"{attempt}.txt"; log.parent.mkdir(parents=True,exist_ok=True)
        env=dict(os.environ); env["PYTORCH_CUDA_ALLOC_CONF"]="expandable_segments:True"
        print(json.dumps({"state":"TRAINING_ATTEMPT_START","run_id":subrun,"batch":cfg["batch_size"],
                          "accumulation":cfg["gradient_accumulation_steps"],"resume":cfg["resume_from"]}),flush=True)
        output=[]
        with log.open("a",encoding="utf-8") as fp:
            proc=subprocess.Popen([sys.executable,"scripts/train.py","--config",str(cfg_path)],
                cwd=ROOT,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,bufsize=1)
            assert proc.stdout is not None
            for line in proc.stdout: print(line,end="",flush=True); fp.write(line); fp.flush(); output.append(line)
            code=proc.wait()
        if code==0:
            summary_file=Path(cfg["metric_dir"])/f"{subrun}_training.json"
            if not summary_file.is_file(): raise FileNotFoundError(f"Trainer exit 0 but summary missing: {summary_file}")
            summary=readj(summary_file); best=Path(summary["checkpoint_best"]); latest=Path(summary["checkpoint_latest"])
            if summary.get("state")!="FINE_TUNING_COMPLETED" or summary.get("training_was_run_on_real_data") is not True:
                raise ValueError("Trainer did not certify real-data completion")
            payload=torch.load(best,map_location="cpu",weights_only=False)
            if payload.get("state")!="FINE_TUNING_CHECKPOINT" or payload.get("source_onnx_sha256")!=sha(weights):
                raise ValueError("Best checkpoint is invalid or not based on current Buffalo")
            if payload.get("parameter_change_summary",{}).get("changed_parameter_tensors",0)<=0:
                raise ValueError("No backbone weight update proven")
            write_once(summary_path,summary)
            return summary,best
        text="".join(output)
        if "out of memory" not in text.lower() or retry>=2:
            raise RuntimeError(f"Training failed exit={code}; log={log}\n{text[-10000:]}")
        retry+=1
        prev_latest=out/"latest.pt" if (out/"latest.pt").is_file() else prev_latest
        prev_best=out/"best.pt" if (out/"best.pt").is_file() else prev_best
        cfg0["batch_size"]=max(1,int(cfg0["batch_size"])//2)
        cfg0["gradient_accumulation_steps"]=max(int(cfg0.get("gradient_accumulation_steps",1)),
            math.ceil(effective/cfg0["batch_size"]))
        print(f"CUDA OOM recovery {retry}/2; reduced batch to {cfg0['batch_size']}, increased accumulation.",flush=True)
        next_no+=1


def execute(run_id, run_root):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",run_id): raise ValueError("Unsafe run id")
    if not torch.cuda.is_available(): raise RuntimeError("GPU_TRAINING_BLOCKED: CUDA unavailable")
    run_root=Path(run_root).resolve(); run_root.mkdir(parents=True,exist_ok=True)
    data=ROOT/"dataset/digiface/processed_320"; split=ROOT/"dataset/digiface/splits_final_seed42_20261128"
    weights=ROOT/"models/original/buffalo_l/w600k_r50.onnx"
    ruda=readj(ROOT/"reports/digiface_ruda_acceptance.json")
    cloud=readj(ROOT/"reports/digiface_cloud_processing_authorization_20261128.json")
    if "user-provided" not in ruda.get("record_type","").lower(): raise RuntimeError("No group R-UDA acceptance record")
    if "authorized" not in cloud.get("record_type","").lower() or "Google Drive" not in cloud.get("destination",""):
        raise RuntimeError("No recorded user authorization for Google Drive/Colab processing")
    if not weights.is_file(): raise FileNotFoundError(weights)
    audit=verify_dataset(data,split)
    write_once(run_root/"reports/dataset_preflight.json",audit)
    gpu={"python":sys.version.split()[0],"torch":torch.__version__,"cuda":torch.version.cuda,
         "gpu":torch.cuda.get_device_name(0),"vram_gib":round(torch.cuda.get_device_properties(0).total_memory/1024**3,3)}
    weight_report=run_root/"preflight/weight_compatibility.json"; weight_report.parent.mkdir(parents=True,exist_ok=True)
    if weight_report.is_file():
        check=readj(weight_report)
        if check.get("state")!="VERIFIED" or check.get("weights_sha256")!=sha(weights): raise ValueError("Existing weight report invalid")
    else:
        cmd([sys.executable,"scripts/verify_weights.py","--weights",weights,"--output",weight_report])
        check=readj(weight_report)
    if check.get("state")!="VERIFIED" or check.get("mapping",{}).get("mapped_initializers")!=237:
        raise RuntimeError("Buffalo ONNX/PyTorch verification failed")
    labels=readj(split/"labels.json")
    smoke=real_smoke(weights,split/"train.jsonl",data,labels)
    write_once(run_root/"preflight/real_data_smoke.json",smoke)
    baseline_dir=run_root/"validation/baseline"; baseline_dir.mkdir(parents=True,exist_ok=True)
    baseline_json=baseline_dir/f"{run_id}_buffalo_original.json"
    if baseline_json.exists():
        baseline=readj(baseline_json)
        if baseline.get("model",{}).get("sha256")!=sha(weights) or baseline.get("dataset",{}).get("validation_manifest_sha256")!=sha(split/"validation.jsonl"):
            raise ValueError("Baseline is for different model or validation inputs")
    else:
        cmd([sys.executable,"scripts/evaluate_baseline.py","--output-dir",baseline_dir,
             "--run-id",f"{run_id}_buffalo_original","--target-far","0.01",
             "--split-root",split,"--dataset-root",data])
    cfg=yaml.safe_load((ROOT/"configs/final/final_train_20261128_seed42.yaml").read_text(encoding="utf-8"))
    required={"seed":42,"train_from":"layer4","freeze_mode":"partial","backbone_learning_rate":1e-5,
              "arcface_head_learning_rate":1e-4,"optimizer":"adamw","scheduler":"cosine"}
    for k,v in required.items():
        if cfg.get(k)!=v: raise ValueError(f"Final A config mismatch: {k}={cfg.get(k)} expected {v}")
    training,best=train_final(run_id,run_root,cfg,data,split,weights,weight_report)
    return finish_evaluation(run_id,run_root,audit,gpu,smoke,training,best,weights,data,split,cfg,baseline_json)
def finish_evaluation(run_id,run_root,audit,gpu,smoke,training,best,weights,data,split,cfg,baseline_json):
    # Exporter enforces project-contained artifact paths; verified copy preserves Drive checkpoints.
    local_ckpt=ROOT/"checkpoints"/f"final_selected_{run_id}.pt"
    if local_ckpt.exists() and sha(local_ckpt)!=sha(best): raise FileExistsError(local_ckpt)
    if not local_ckpt.exists(): shutil.copy2(best,local_ckpt)
    local_model=ROOT/"models/finetuned"/run_id; local_model.mkdir(parents=True,exist_ok=True)
    onnx=local_model/"iresnet50_arcface_final.onnx"; export_path=local_model/"onnx_export_verification.json"
    if not onnx.exists() or not export_path.exists():
        cmd([sys.executable,"scripts/export_onnx.py","--checkpoint",local_ckpt,"--output",onnx,
             "--report",export_path,"--device","cpu"])
    export=readj(export_path)
    if export.get("state")!="ONNX_EXPORT_VERIFIED" or export.get("checkpoint_sha256")!=sha(best):
        raise RuntimeError("ONNX export does not match selected checkpoint")
    parity_path=ROOT/"results/metrics"/f"real_image_parity_{run_id}.json"
    if not parity_path.exists():
        cmd([sys.executable,"scripts/verify_onnx_real_images.py","--checkpoint",local_ckpt,
             "--onnx",onnx,"--manifest",split/"validation.jsonl","--image-root",data,
             "--output",parity_path,"--samples","6"])
    parity=readj(parity_path)
    if parity.get("state")!="REAL_IMAGE_ONNX_PARITY_VERIFIED": raise RuntimeError("Real-image ONNX parity failed")
    onnx_drive=run_root/"models/iresnet50_arcface_final.onnx"
    exp_drive=run_root/"reports/onnx_export_verification.json"
    parity_drive=run_root/"reports/real_image_parity.json"
    copy_verified(onnx,onnx_drive); copy_verified(export_path,exp_drive); copy_verified(parity_path,parity_drive)

    eval_dir=run_root/"validation/comparison"; charts=run_root/"validation/charts"
    eval_dir.mkdir(parents=True,exist_ok=True); charts.mkdir(parents=True,exist_ok=True)
    eval_cfg={"original_onnx":str(weights),"finetuned_checkpoint":str(best),"finetuned_onnx":str(onnx),
        "split_root":str(split),"dataset_root":str(data),
        "train_config":str(ROOT/"configs/final/final_train_20261128_seed42.yaml"),
        "results_dir":str(eval_dir),"chart_dir":str(charts),"target_far":0.01,
        "similarity":"max_cosine","test_access":"locked","batch_size":8,"device":"cpu"}
    eval_config=ROOT/"configs/final"/f"runtime_evaluation_{run_id}.yaml"
    text=yaml.safe_dump(eval_cfg,sort_keys=False,allow_unicode=True)
    if eval_config.exists() and eval_config.read_text(encoding="utf-8")!=text: raise FileExistsError(eval_config)
    if not eval_config.exists(): eval_config.write_text(text,encoding="utf-8")
    comparison_path=eval_dir/f"validation_{run_id}_comparison.json"
    comparison_csv=eval_dir/f"validation_{run_id}_comparison.csv"
    if comparison_path.exists():
        comparison=readj(comparison_path)
        if comparison.get("state")!="EVALUATED" or comparison.get("target_split")!="validation": raise ValueError("Invalid existing Validation comparison")
    else:
        cmd([sys.executable,"scripts/evaluate.py","--config",eval_config,"--split","validation","--run-id",run_id])
        comparison=readj(comparison_path)
    decision_path=run_root/"validation/model_selection.json"
    if decision_path.exists():
        decision=readj(decision_path)
        if decision.get("validation_comparison_sha256")!=sha(comparison_path): raise ValueError("Selection hash mismatch")
    else:
        cmd([sys.executable,"scripts/select_final_model.py","--comparison",comparison_path,
             "--output",decision_path,"--target-far","0.01"])
        decision=readj(decision_path)
    if decision.get("test_used_for_selection") is not False: raise ValueError("Test influenced model selection")

    final_summary_path=run_root/"training/final_training_summary.json"
    write_once(final_summary_path,training)
    report_dir=run_root/"reports"; report_dir.mkdir(parents=True,exist_ok=True)
    model_metrics=comparison["models"]
    def fmt(value,n=4): return "N/A" if value is None else (f"{value:.{n}f}" if isinstance(value,(int,float)) else str(value))
    def model_row(name):
        item=model_metrics[name]; m=item["target_metrics"]; t=item["embedding_timing"]
        return [name,fmt(item["validation_threshold"]["threshold"],6),
            f'{m["known_correct_count"]}/{m["known_probe_count"]}',fmt(m["known_identification_accuracy"]),
            f'{m["unknown_correct_rejection_count"]}/{m["unknown_probe_count"]}',
            fmt(m["unknown_false_accept_rate"]),fmt(m["known_false_reject_rate"]),
            fmt(m["known_identity_misidentification_rate"]),fmt(m["open_set_identification_accuracy"]),
            fmt(m["classification_metrics"]["macro_f1"]),fmt(t["embedding_time_per_image_ms_mean"],3),
            fmt(item["matching_time_ms_per_probe"],3),str(item.get("inference_model_bytes"))]
    history=training.get("history",[]); cfg_used=training["training_config"]
    epoch_csv=Path(cfg_used["log_dir"])/f'{training["run_id"]}_epochs.csv'
    report_lines=[
        "# ArcFace PBL4 — so sánh Buffalo-L original và fine-tuned final","",
        "## Phạm vi dữ liệu","",
        "DigiFace là dữ liệu tổng hợp, chỉ sử dụng cho nghiên cứu học thuật phi thương mại theo R-UDA. Không suy rộng trực tiếp sang nhận diện nhân viên/webcam.",
        f'- {audit["aligned_images"]} ảnh căn chỉnh, {audit["identities"]} danh tính.',
        f'- Train: {audit["train_images"]} ảnh / {audit["train_identities"]} danh tính.',
        f'- Validation: {audit["validation_rows"]} dòng gồm 5 gallery, 355 known probes, 358 unknown probes.',
        "- Train/Validation/Test tách danh tính. Tập Test mới vẫn NOT ESTABLISHED vì nguồn DigiFace và Test lịch sử đã tham gia phát triển; không chạy metrics Test.",
        "- Kiểm tra gần trùng trước đây bị giới hạn 2.000.000 cặp và có cờ scan truncated; không tuyên bố không có near-duplicates.",
        "","## Fine-tuning","",
        "- Model 1: Buffalo-L original ONNX không đổi.",
        "- Model 2: IResNet50 512D khởi tạo từ Buffalo-L, ArcFace head chỉ trong huấn luyện, chỉ fine-tune layer4.",
        f'- GPU {gpu["gpu"]}, VRAM {gpu["vram_gib"]} GiB, CUDA {gpu["cuda"]}; seed 42; AdamW; LR backbone 1e-5, head 1e-4; cosine; tối đa 10 epoch; early stopping 3.',
        f'- Epoch thật: {len(history)}; optimizer steps {training["optimizer_steps"]}; epoch chọn {training["selected_epoch"]}; thời gian {training["training_elapsed_seconds"]:.1f}s.',
        f'- Loss cuối {fmt(history[-1]["training_loss"],6) if history else "N/A"}; tensor backbone đổi {training["parameter_change_summary"]["changed_parameter_tensors"]}/{training["parameter_change_summary"]["parameter_tensor_count"]}.',
        f'- Best checkpoint: {best}; SHA-256 {sha(best)}.',
        "","## So sánh trên Validation","",
        "| Model | Threshold | Known đúng | Known acc | Unknown reject | FAR | FRR | Known nhầm | Open-set acc | Macro-F1 | ms/embed | ms/match | Bytes |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        "| "+" | ".join(model_row("buffalo_original"))+" |",
        "| "+" | ".join(model_row("buffalo_finetuned"))+" |",
        f'- Chọn theo Validation: {decision["selected_model"]}. {decision["selection_rule"]}',
        "- Mỗi model tạo gallery embedding riêng; MAX Cosine; threshold riêng được hiệu chỉnh trên Validation với target FAR 1%. Validation chỉ có 5 danh tính known và 5 unknown nên độ bất định lớn.",
        "","## Lịch sử A/B/C","",
        "A/B/C là các thí nghiệm phát triển, không phải mô hình đối chứng cuối. Số liệu 44/45, 37/45 và A/B/C 45/45 thuộc Validation lịch sử 45 probes; không gộp với split mới và không được xem là Test. Lượt cuối khởi tạo lại từ Buffalo pretrained.",
        "","## Xuất và giới hạn","",
        f'- ONNX export: {export["state"]}; checkpoint hash {export["checkpoint_sha256"]}; ONNX SHA-256 {sha(onnx_drive)}.',
        f'- Ảnh thực parity: {parity["state"]}.',
        f'- Train log: {epoch_csv}; Validation comparison: {comparison_path}; checkpoint được giữ riêng trên Drive.',
        "- Không tích hợp vào production. Kết luận độc lập cuối: NOT ESTABLISHED; cần test mới, chưa từng dùng để xem/chọn mô hình.",
        ""
    ]
    report_text="\n".join(report_lines)
    report_main=report_dir/"ARCFACE_FINAL_2_MODELS_TRAIN_VAL_TEST.md"
    report_short=report_dir/"CHATGPT_PBL4_FINAL_HANDOFF.md"
    for path in (report_main,report_short):
        if path.exists() and path.read_text(encoding="utf-8")!=report_text: raise FileExistsError(f"Preserving different report: {path}")
        if not path.exists(): path.write_text(report_text,encoding="utf-8")
    summary={"state":"TRAINING_COMPLETED_VALIDATION_ASSESSED_INDEPENDENT_TEST_PENDING",
        "run_id":run_id,"dataset":audit,"gpu":gpu,"smoke_test":smoke,"training":training,
        "baseline_validation":str(baseline_json),"comparison":str(comparison_path),
        "comparison_sha256":sha(comparison_path),"selection":decision["selected_model"],
        "selection_decision":decision,"checkpoint":str(best),"checkpoint_sha256":sha(best),
        "onnx":str(onnx_drive),"onnx_sha256":sha(onnx_drive),"onnx_export_report":str(exp_drive),
        "real_image_parity_report":str(parity_drive),"test_status":"NOT_ESTABLISHED",
        "test_metrics_created":False,"production_integrated":False}
    summary_path=report_dir/"final_experiment_summary.json"; write_once(summary_path,summary)
    package=run_root/f"pbl4_arcface_final_results_{run_id}.zip"
    if not package.exists():
        items={
            "reports/ARCFACE_FINAL_2_MODELS_TRAIN_VAL_TEST.md":report_main,
            "reports/CHATGPT_PBL4_FINAL_HANDOFF.md":report_short,
            "reports/final_experiment_summary.json":summary_path,
            "reports/onnx_export_verification.json":exp_drive,
            "reports/real_image_parity.json":parity_drive,
            "validation/baseline.json":baseline_json,
            "validation/comparison.json":comparison_path,
            "validation/comparison.csv":comparison_csv,
            "validation/model_selection.json":decision_path,
            "models/iresnet50_arcface_final.onnx":onnx_drive,
            "configs/final_training.yaml":ROOT/"configs/final/final_train_20261128_seed42.yaml",
            "logs/epoch_metrics.csv":epoch_csv}
        for base,folder in (("charts/training",run_root/"training"),("charts/validation",run_root/"validation/charts")):
            for img in folder.rglob("*.png"): items[f"{base}/{img.name}"]=img
        for label,path in items.items():
            if not path.is_file(): raise FileNotFoundError(f"Result artifact missing: {path}")
        manifest={"bundle_type":"PBL4_ARCFACE_FINAL_RESULTS","run_id":run_id,
            "contains_dataset_images":False,"checkpoint_separately_in_drive":str(best),
            "files":[{"path":n,"bytes":p.stat().st_size,"sha256":sha(p)} for n,p in sorted(items.items())]}
        with zipfile.ZipFile(package,"x",allowZip64=True,compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            for n,p in sorted(items.items()): z.write(p,n,compress_type=zipfile.ZIP_STORED if p.suffix.lower() in (".onnx",".png",".pt") else zipfile.ZIP_DEFLATED)
            z.writestr("RESULTS_BUNDLE_MANIFEST.json",json.dumps(manifest,ensure_ascii=False,indent=2))
    with zipfile.ZipFile(package) as z:
        if z.testzip(): raise ValueError("Result package CRC failure")
    return {"state":summary["state"],"run_id":run_id,"gpu":gpu,"dataset":audit,
        "smoke_test":smoke,"training":training,"baseline_validation":str(baseline_json),
        "validation_comparison":str(comparison_path),"selected_model":decision["selected_model"],
        "checkpoint":str(best),"checkpoint_sha256":sha(best),"onnx":str(onnx_drive),
        "onnx_sha256":sha(onnx_drive),"export_report":str(exp_drive),"real_image_parity":str(parity_drive),
        "reports":[str(report_main),str(report_short)],"results_package":str(package),
        "results_package_sha256":sha(package),"test_status":"NOT_ESTABLISHED","production_integrated":False}


def main():
    p=argparse.ArgumentParser(description="Run one final Buffalo-L ArcFace fine-tune and Validation-only comparison")
    p.add_argument("--run-id",required=True); p.add_argument("--run-root",required=True,type=Path)
    a=p.parse_args()
    result=execute(a.run_id,a.run_root)
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
    return 0

if __name__=="__main__": raise SystemExit(main())
