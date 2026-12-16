from __future__ import annotations
import csv, hashlib, json, math, os, random, shutil, time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import onnxruntime as ort
from scipy.stats import beta, rankdata

SEED = 20261215
BOOT = 2000
SESSIONS = 12
MODEL_SHA = "38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373"
MANIFEST_SHA = "dd476098035a7aa45dfb1a9405b68c9d726808a4fcf34ef81a9dd63b550c5caa"
MODEL = Path(r"C:\PBL4\source\DoAn_ChamCong_AI_Finetuned_Test\models\finetuned\iresnet50_arcface_final.onnx")
PROFILE = Path(r"C:\PBL4\source\DoAn_ChamCong_AI_Finetuned_Test\models\model_profiles.json")
DATA = Path(r"C:\PBL4\AI_Training\dataset\digiface\independent_test_aligned_p1_20261128_det320")
MANIFEST = Path(r"C:\PBL4\AI_Training\dataset\digiface\independent_test_protocol_p1_seed42_20261128\test_manifest.jsonl")
SOURCE_LOCK = MANIFEST.parent / "protocol_lock.json"
OUT = Path(r"C:\PBL4\reports\face_duplicate_threshold_20261215_run01")
Z = 1.959963984540054

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def hash_text(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()

def save_json(path,obj):
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    os.replace(tmp,path)

def save_csv(path,rows,fields=None):
    if not rows: raise ValueError("empty output: "+path.name)
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]),extrasaction="ignore")
        w.writeheader(); w.writerows(rows)

def wilson(k,n):
    if not n:return [None,None]
    p=k/n; d=1+Z*Z/n
    c=(p+Z*Z/(2*n))/d; m=Z*math.sqrt(p*(1-p)/n+Z*Z/(4*n*n))/d
    return [max(0,c-m),min(1,c+m)]

def cp(k,n):
    if not n:return [None,None]
    return [0.0 if k==0 else float(beta.ppf(.025,k,n-k+1)),
            1.0 if k==n else float(beta.ppf(.975,k+1,n-k))]

def read_inputs():
    if sha(MODEL)!=MODEL_SHA: raise RuntimeError("Fine-tuned model hash mismatch.")
    profile=json.loads(PROFILE.read_text(encoding="utf-8-sig"))
    if profile.get("default_profile")!="finetuned" or profile["profiles"]["finetuned"]["sha256"].lower()!=MODEL_SHA:
        raise RuntimeError("The active model profile does not pin this Fine-tuned model.")
    if sha(MANIFEST)!=MANIFEST_SHA: raise RuntimeError("Held-out manifest checksum mismatch.")
    source_lock=json.loads(SOURCE_LOCK.read_text(encoding="utf-8-sig"))
    if source_lock.get("test_used_for_selection_or_threshold_calibration") is not False:
        raise RuntimeError("The source protocol lock is invalid.")
    if source_lock.get("models",{}).get("buffalo_finetuned",{}).get("sha256")!=MODEL_SHA:
        raise RuntimeError("Held-out protocol points to a different model.")
    rows=[json.loads(x) for x in MANIFEST.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    if len(rows)!=7169: raise RuntimeError(f"Unexpected manifest rows: {len(rows)}")
    grouped={}
    for r in rows:
        if r.get("role") in {"gallery","probe","unknown_probe"}: grouped.setdefault(r["identity"],[]).append(r)
    if len(grouped)!=100 or min(map(len,grouped.values()))<60:
        raise RuntimeError("Not enough disjoint crops per identity.")
    return rows,grouped

def make_plans(grouped):
    ids=sorted(grouped); random.Random(SEED).shuffle(ids)
    valids, testids=ids[:50],ids[50:]
    if set(valids)&set(testids): raise RuntimeError("identity leakage")
    plans={}
    for name,prefix,splitids,role_seed in (("validation","V",valids,SEED+1),("test","T",testids,SEED+2)):
        roleids=list(splitids); random.Random(role_seed).shuffle(roleids)
        known=set(roleids[:25]); alias={i:f"{prefix}{n:03d}" for n,i in enumerate(sorted(splitids),1)}
        galleries=[]; candidates=[]; selected={}
        for identity in sorted(splitids):
            items=sorted(grouped[identity],key=lambda r:r["path"])
            seed=int(hash_text(f"{SEED}|{name}|{identity}")[:16],16)
            random.Random(seed).shuffle(items)
            if identity in known:
                grow=items[:5]; qrows=items[5:65]
                if len(grow)!=5 or len(qrows)!=SESSIONS*5: raise RuntimeError("short known identity")
                galleries.append({"id":identity,"alias":alias[identity],"rows":grow})
            else:
                qrows=items[:SESSIONS*5]
                if len(qrows)!=SESSIONS*5: raise RuntimeError("short unknown identity")
            for attempt in range(SESSIONS):
                candidates.append({"id":identity,"alias":alias[identity],"attempt":attempt+1,
                                   "duplicate":identity in known,"rows":qrows[attempt*5:(attempt+1)*5]})
            for r in ((grow if identity in known else [])+qrows): selected[r["path"]]=r
        gp={r["path"] for g in galleries for r in g["rows"]}
        qp={r["path"] for c in candidates for r in c["rows"]}
        if gp&qp: raise RuntimeError("gallery/probe image overlap")
        if len(galleries)!=25 or sum(c["duplicate"] for c in candidates)!=300 or sum(not c["duplicate"] for c in candidates)!=300:
            raise RuntimeError("unexpected trial counts")
        plans[name]={"name":name,"prefix":prefix,"ids":sorted(splitids),"known":sorted(known),
                     "unknown":sorted(set(splitids)-known),"alias":alias,"galleries":galleries,
                     "candidates":candidates,"rows":list(selected.values())}
    return plans

def read_blob(row):
    root=DATA.resolve(); p=(root/row["path"]).resolve()
    if root not in p.parents: raise RuntimeError("manifest path escape")
    if sha(p)!=row["processed_sha256"]: raise RuntimeError("aligned image SHA mismatch")
    im=cv2.imread(str(p),cv2.IMREAD_COLOR)
    if im is None or im.shape!=(112,112,3): raise RuntimeError("invalid aligned 112 crop")
    blob=cv2.dnn.blobFromImage(im,1/127.5,(112,112),(127.5,127.5,127.5),swapRB=True)
    return np.asarray(blob,dtype=np.float32)

def embed(session, rows, input_name, split):
    result={}; start=time.perf_counter(); batch=16
    for offset in range(0,len(rows),batch):
        chunk=rows[offset:offset+batch]
        x=np.concatenate([read_blob(r) for r in chunk],axis=0)
        y=np.asarray(session.run(None,{input_name:x})[0],dtype=np.float32)
        if y.shape!=(len(chunk),512) or not np.isfinite(y).all(): raise RuntimeError("invalid ONNX 512D output")
        norms=np.linalg.norm(y,axis=1,keepdims=True)
        if not np.isfinite(norms).all() or np.any(norms<=1e-12): raise RuntimeError("invalid embedding norm")
        y=(y/norms).astype(np.float32,copy=False)
        for r,v in zip(chunk,y,strict=True): result[r["path"]]=v
        done=min(offset+len(chunk),len(rows))
        if done==len(rows) or done//256!=(done-len(chunk))//256:
            print(f"PROGRESS {split} {done}/{len(rows)} images elapsed={time.perf_counter()-start:.1f}s",flush=True)
    return result

def php_normalize(v):
    a=np.asarray(v,dtype=np.float64); n=float(np.linalg.norm(a))
    if not math.isfinite(n) or n<=1e-12: raise RuntimeError("invalid decoded vector")
    return a/n

def score(plan, vectors):
    gallery={g["id"]:np.stack([php_normalize(vectors[r["path"]]) for r in g["rows"]]) for g in plan["galleries"]}
    trials=[]; pairs=[]
    for c in plan["candidates"]:
        q=np.stack([php_normalize(vectors[r["path"]]) for r in c["rows"]])
        per={}
        for gid,gv in gallery.items():
            s=float(np.max(q@gv.T)); per[gid]=s
            pairs.append({"split":plan["name"],"candidate_person":c["alias"],"attempt":c["attempt"],
                          "gallery_person":plan["alias"][gid],"same_identity":str(gid==c["id"]).lower(),
                          "max_5x5_cosine":f"{s:.10f}"})
        best=max(per,key=per.get); bestscore=per[best]
        trials.append({"split":plan["name"],"candidate_person":c["alias"],"attempt":c["attempt"],
                       "truth":"duplicate" if c["duplicate"] else "unique","best_score":float(bestscore),
                       "best_gallery_person":plan["alias"][best],"best_is_true_identity":bool(best==c["id"]),
                       "genuine_score":per.get(c["id"]) if c["duplicate"] else None,
                       "max_impostor_score":max(v for k,v in per.items() if k!=c["id"]) if c["duplicate"] else bestscore})
    return trials,pairs

def auc_score(trials):
    pos=[r for r in trials if r["truth"]=="duplicate"]; neg=[r for r in trials if r["truth"]=="unique"]
    if not pos or not neg:return float("nan")
    y=np.array([1]*len(pos)+[0]*len(neg)); s=np.array([r["best_score"] for r in pos+neg])
    ranks=rankdata(s,method="average"); n=int(y.sum())
    return float((ranks[y==1].sum()-n*(n+1)/2)/(n*(len(y)-n)))

def metrics(trials,t):
    pos=[r for r in trials if r["truth"]=="duplicate"]; neg=[r for r in trials if r["truth"]=="unique"]
    tp=sum(r["best_score"]>=t for r in pos); fp=sum(r["best_score"]>=t for r in neg)
    fn=len(pos)-tp; tn=len(neg)-fp; wrong=sum(r["best_score"]>=t and not r["best_is_true_identity"] for r in pos)
    tpr=tp/len(pos) if pos else 0.; far=fp/len(neg) if neg else 0.
    return {"threshold":float(t),"TP":tp,"FP":fp,"FN":fn,"TN":tn,
            "duplicate_recall_TPR":tpr,"miss_rate_FRR":fn/len(pos) if pos else 0.,
            "false_duplicate_rate_FAR":far,"specificity":tn/len(neg) if neg else 0.,
            "balanced_accuracy":(tpr+(tn/len(neg) if neg else 0.))/2,"youden_j":tpr-far,
            "duplicate_alert_precision":tp/(tp+fp) if tp+fp else 0.,
            "wrong_identity_alerts":wrong,"wrong_identity_rate":wrong/len(pos) if pos else 0.,
            "open_set_accuracy":(tp+tn)/(len(pos)+len(neg)) if pos or neg else 0.,
            "positive_trials":len(pos),"unique_trials":len(neg),"total_trials":len(pos)+len(neg),
            "ROC_AUC":auc_score(trials)}

def select_validation(trials):
    scores=np.unique([r["best_score"] for r in trials])
    ts=np.unique(np.r_[0.,1.,scores[(scores>=0)&(scores<=1)]])
    ms=[metrics(trials,float(t)) for t in ts]
    j=max(m["youden_j"] for m in ms)
    choices=[(float(t),m) for t,m in zip(ts,ms) if abs(m["youden_j"]-j)<=1e-12]
    return sorted(choices,key=lambda x:(x[1]["false_duplicate_rate_FAR"],-x[0]))[0], list(zip(ts,ms))

def uncertainty(trials,t,seed):
    pos=[r for r in trials if r["truth"]=="duplicate"]; neg=[r for r in trials if r["truth"]=="unique"]
    tp=sum(r["best_score"]>=t for r in pos); fp=sum(r["best_score"]>=t for r in neg)
    def boot(rows, success, local_seed):
        groups={}
        for r in rows: groups.setdefault(r["candidate_person"],[]).append(bool(success(r)))
        keys=sorted(groups); rng=random.Random(local_seed); vals=[]
        for _ in range(BOOT):
            chosen=[rng.choice(keys) for _ in keys]
            items=[v for k in chosen for v in groups[k]]
            vals.append(sum(items)/len(items))
        return [float(np.quantile(vals,.025)),float(np.quantile(vals,.975))]
    pg={}; ng={}
    for r in pos: pg.setdefault(r["candidate_person"],[]).append(r)
    for r in neg: ng.setdefault(r["candidate_person"],[]).append(r)
    missed=sum(any(r["best_score"]<t for r in v) for v in pg.values())
    alerted=sum(any(r["best_score"]>=t for r in v) for v in ng.values())
    return {"TPR_Wilson95":wilson(tp,len(pos)),"FAR_Wilson95":wilson(fp,len(neg)),
            "TPR_cluster_bootstrap95":boot(pos,lambda r:r["best_score"]>=t,seed),
            "FAR_cluster_bootstrap95":boot(neg,lambda r:r["best_score"]>=t,seed+1),
            "identity_any_miss":missed,"positive_identity_count":len(pg),
            "identity_any_false_alert":alerted,"unique_identity_count":len(ng),
            "identity_any_miss_exact95":cp(missed,len(pg)),
            "identity_any_false_alert_exact95":cp(alerted,len(ng))}

def roc(trials,split):
    scores=np.array([r["best_score"] for r in trials]); labels=np.array([r["truth"]=="duplicate" for r in trials])
    ts=np.unique(scores)[::-1]
    ts=np.r_[np.nextafter(scores.max(),np.inf),ts,np.nextafter(scores.min(),-np.inf)]
    rows=[]
    for t in ts:
        p=scores>=t; tp=int(np.sum(p&labels)); fp=int(np.sum(p&~labels))
        fn=int(np.sum(~p&labels)); tn=int(np.sum(~p&~labels))
        rows.append({"split":split,"threshold":float(t),"FAR":fp/int(np.sum(~labels)),
                     "TPR":tp/int(np.sum(labels)),"FRR":fn/int(np.sum(labels)),
                     "TP":tp,"FP":fp,"FN":fn,"TN":tn})
    return rows

def distribution(pairs):
    buckets={}
    for r in pairs:
        k=(r["split"],"same_identity" if r["same_identity"]=="true" else "different_identity")
        buckets.setdefault(k,[]).append(float(r["max_5x5_cosine"]))
    rows=[]
    for (split,kind),vals in sorted(buckets.items()):
        a=np.asarray(vals)
        rows.append({"split":split,"comparison":kind,"n":len(a),"mean":float(a.mean()),
                     "std":float(a.std(ddof=1)),"min":float(a.min()),"p01":float(np.quantile(a,.01)),
                     "p05":float(np.quantile(a,.05)),"p25":float(np.quantile(a,.25)),
                     "median":float(np.median(a)),"p75":float(np.quantile(a,.75)),
                     "p95":float(np.quantile(a,.95)),"p99":float(np.quantile(a,.99)),
                     "max":float(a.max())})
    return rows,buckets

def main():
    if OUT.exists(): raise FileExistsError("Refusing to overwrite "+str(OUT))
    for p in (MODEL,PROFILE,DATA,MANIFEST,SOURCE_LOCK):
        if not p.exists(): raise FileNotFoundError(str(p))
    if sha(MODEL)!=MODEL_SHA: raise RuntimeError("model hash mismatch")
    rows,grouped=read_inputs(); plans=make_plans(grouped)
    vid=set(plans["validation"]["ids"]); tid=set(plans["test"]["ids"])
    vpaths={r["path"] for r in plans["validation"]["rows"]}; tpaths={r["path"] for r in plans["test"]["rows"]}
    if vid&tid or vpaths&tpaths: raise RuntimeError("Validation/Test leakage")
    OUT.mkdir(parents=True,exist_ok=False)
    shutil.copy2(Path(__file__),OUT/"run_experiment.py")
    protocol={"state":"LOCKED_BEFORE_VALIDATION_SCORING","seed":SEED,
              "validation_identity_count":len(vid),"test_identity_count":len(tid),
              "validation_identity_set_sha256":hash_text("\n".join(sorted(vid))),
              "test_identity_set_sha256":hash_text("\n".join(sorted(tid))),
              "identity_overlap":len(vid&tid),"selected_image_overlap":len(vpaths&tpaths),
              "gallery_identities_each_split":25,"unique_candidate_identities_each_split":25,
              "gallery_samples_per_identity":5,"candidate_sessions_per_identity":SESSIONS,
              "candidate_samples_per_attempt":5,
              "matching":"For every employee, MAX cosine over the 5 by 5 vector matrix; select best employee; classify duplicate when best score >= threshold.",
              "selection":"Validation-only maximum Youden J (TPR-FAR); ties prefer lower FAR.",
              "validation_images":len(vpaths),"test_images":len(tpaths),
              "model_sha256":MODEL_SHA,"manifest_sha256":MANIFEST_SHA,
              "source_caveats":["P1 pool was included in a prior exploratory recognition report; Test is identity-disjoint in this experiment, not a first-use blind dataset.",
                                "DigiFace is synthetic and has no five-pose enrollment labels."]}
    save_json(OUT/"protocol_lock.json",protocol)
    options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
    options.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL; options.log_severity_level=3
    options.add_session_config_entry("session.intra_op.allow_spinning","0")
    options.add_session_config_entry("session.inter_op.allow_spinning","0")
    session=ort.InferenceSession(str(MODEL),sess_options=options,providers=["CPUExecutionProvider"])
    ii,oi=session.get_inputs()[0],session.get_outputs()[0]
    if ii.shape[1:]!=[3,112,112] or oi.shape[1:]!=[512] or session.get_providers()!=["CPUExecutionProvider"]:
        raise RuntimeError(f"unexpected ONNX signature/provider: {ii.shape} {oi.shape} {session.get_providers()}")
    print(f"MODEL verified sha256={MODEL_SHA}; output=512D; CPU",flush=True)
    vp=plans["validation"]
    print(f"Embedding Validation: {len(vp['rows'])} images",flush=True)
    ve=embed(session,vp["rows"],ii.name,"validation")
    vt,vpairs=score(vp,ve)
    (threshold,vmetrics),candidate_metrics=select_validation(vt)
    vu=uncertainty(vt,threshold,SEED+3)
    threshold_lock={"state":"LOCKED_BEFORE_TEST_SCORING","threshold":threshold,
                    "selection_rule":"Maximum Youden J on Validation; ties prefer lower Validation FAR",
                    "validation_metrics":vmetrics,"validation_uncertainty":vu,
                    "test_scores_computed_before_lock":False,"model_sha256":MODEL_SHA,
                    "protocol_lock_sha256":sha(OUT/"protocol_lock.json"),
                    "locked_at_utc":datetime.now(timezone.utc).isoformat()}
    save_json(OUT/"threshold_lock.json",threshold_lock)
    print(f"THRESHOLD_LOCKED {threshold:.12f}; val TPR={vmetrics['duplicate_recall_TPR']:.4%}; FAR={vmetrics['false_duplicate_rate_FAR']:.4%}",flush=True)
    del ve
    tp=plans["test"]
    print(f"Embedding Test only after threshold lock: {len(tp['rows'])} images",flush=True)
    te=embed(session,tp["rows"],ii.name,"test")
    tt,tpairs=score(tp,te); tmetrics=metrics(tt,threshold); tu=uncertainty(tt,threshold,SEED+4)
    vm=metrics(vt,threshold)
    op=[]
    for name,m,u in (("validation",vm,vu),("test",tmetrics,tu)):
        op.append({"split":name,**m,
                   "TPR_Wilson95_low":u["TPR_Wilson95"][0],"TPR_Wilson95_high":u["TPR_Wilson95"][1],
                   "FAR_Wilson95_low":u["FAR_Wilson95"][0],"FAR_Wilson95_high":u["FAR_Wilson95"][1],
                   "TPR_cluster_bootstrap95_low":u["TPR_cluster_bootstrap95"][0],
                   "TPR_cluster_bootstrap95_high":u["TPR_cluster_bootstrap95"][1],
                   "FAR_cluster_bootstrap95_low":u["FAR_cluster_bootstrap95"][0],
                   "FAR_cluster_bootstrap95_high":u["FAR_cluster_bootstrap95"][1],
                   "identity_any_miss":u["identity_any_miss"],
                   "positive_identity_count":u["positive_identity_count"],
                   "identity_any_false_alert":u["identity_any_false_alert"],
                   "unique_identity_count":u["unique_identity_count"],
                   "identity_any_miss_exact95_low":u["identity_any_miss_exact95"][0],
                   "identity_any_miss_exact95_high":u["identity_any_miss_exact95"][1],
                   "identity_any_false_alert_exact95_low":u["identity_any_false_alert_exact95"][0],
                   "identity_any_false_alert_exact95_high":u["identity_any_false_alert_exact95"][1]})
    save_csv(OUT/"operating_point_validation_test.csv",op)
    grid=set(round(i/1000,3) for i in range(1001)); grid.add(threshold)
    sweep=[]
    for t in sorted(grid):
        m=metrics(vt,float(t))
        sweep.append({"threshold":f"{t:.12f}","TP":m["TP"],"FP":m["FP"],"FN":m["FN"],"TN":m["TN"],
                      "TPR":m["duplicate_recall_TPR"],"FRR":m["miss_rate_FRR"],
                      "FAR":m["false_duplicate_rate_FAR"],"specificity":m["specificity"],
                      "balanced_accuracy":m["balanced_accuracy"],"youden_j":m["youden_j"],
                      "precision":m["duplicate_alert_precision"]})
    save_csv(OUT/"threshold_sweep_validation.csv",sweep)
    save_csv(OUT/"registration_trials_validation.csv",vt)
    save_csv(OUT/"registration_trials_test.csv",tt)
    pairs=vpairs+tpairs
    save_csv(OUT/"pairwise_max_5x5_scores.csv",pairs)
    drows,buckets=distribution(pairs); save_csv(OUT/"score_distribution_summary.csv",drows)
    rv,rt=roc(vt,"validation"),roc(tt,"test"); save_csv(OUT/"roc_points.csv",rv+rt)
    cm=[{"truth":"duplicate","predicted_duplicate":tmetrics["TP"],"predicted_unique":tmetrics["FN"]},
        {"truth":"unique","predicted_duplicate":tmetrics["FP"],"predicted_unique":tmetrics["TN"]}]
    save_csv(OUT/"confusion_matrix_test.csv",cm)
    # Plots
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":9})
    fig,axes=plt.subplots(1,2,figsize=(13,5),sharex=True,sharey=True)
    for ax,name in zip(axes,("validation","test")):
        same=buckets[(name,"same_identity")]; diff=buckets[(name,"different_identity")]
        ax.hist(same,bins=45,density=True,alpha=.62,color="#2563eb",label=f"Cùng người (n={len(same)})")
        ax.hist(diff,bins=45,density=True,alpha=.55,color="#f97316",label=f"Khác người (n={len(diff)})")
        ax.axvline(threshold,color="#111827",linestyle="--",label=f"Ngưỡng khóa {threshold:.4f}")
        ax.set_title("Validation" if name=="validation" else "Test · đã khóa ngưỡng")
        ax.set_xlabel("MAX cosine 5 × 5"); ax.grid(alpha=.2); ax.legend(fontsize=8)
    axes[0].set_ylabel("Mật độ"); fig.suptitle("Phân bố cosine so sánh mẫu enrollment")
    fig.tight_layout(); fig.savefig(OUT/"cosine_score_distributions.png",dpi=180,bbox_inches="tight"); plt.close(fig)
    tg=np.asarray(sorted(grid))
    vf=np.array([metrics(vt,float(t))["false_duplicate_rate_FAR"] for t in tg])
    vr=np.array([metrics(vt,float(t))["miss_rate_FRR"] for t in tg])
    tf=np.array([metrics(tt,float(t))["false_duplicate_rate_FAR"] for t in tg])
    tr=np.array([metrics(tt,float(t))["miss_rate_FRR"] for t in tg])
    fig,ax=plt.subplots(figsize=(9,5))
    ax.plot(tg,vf,color="#dc2626",label="Validation · báo trùng nhầm")
    ax.plot(tg,vr,color="#2563eb",label="Validation · bỏ sót trùng")
    ax.plot(tg,tf,color="#f97316",linestyle="--",label="Test · báo trùng nhầm")
    ax.plot(tg,tr,color="#0f766e",linestyle="--",label="Test · bỏ sót trùng")
    ax.axvline(threshold,color="#111827",linestyle=":",label=f"Ngưỡng khóa {threshold:.4f}")
    ax.set(xlabel="Ngưỡng cosine",ylabel="Tỷ lệ",xlim=(0,1),ylim=(0,1.02),title="Tỷ lệ phát hiện và báo trùng nhầm")
    ax.grid(alpha=.2); ax.legend(fontsize=8,ncol=2); fig.tight_layout()
    fig.savefig(OUT/"far_frr_by_threshold.png",dpi=180,bbox_inches="tight"); plt.close(fig)
    fig,ax=plt.subplots(figsize=(7,6))
    ax.plot([r["FAR"] for r in rv],[r["TPR"] for r in rv],color="#2563eb",label=f"Validation AUC={vm['ROC_AUC']:.3f}")
    ax.plot([r["FAR"] for r in rt],[r["TPR"] for r in rt],color="#f97316",label=f"Test AUC={tmetrics['ROC_AUC']:.3f}")
    ax.plot([0,1],[0,1],"--",color="#6b7280",label="Ngẫu nhiên")
    ax.scatter([tmetrics["false_duplicate_rate_FAR"]],[tmetrics["duplicate_recall_TPR"]],color="black",s=45,label="Test tại ngưỡng khóa")
    ax.set(xlabel="FAR",ylabel="Tỷ lệ phát hiện trùng",xlim=(0,1),ylim=(0,1.02),title="ROC theo lượt đăng ký")
    ax.grid(alpha=.2); ax.legend(); fig.tight_layout(); fig.savefig(OUT/"roc_validation_and_test.png",dpi=180,bbox_inches="tight"); plt.close(fig)
    mat=np.array([[tmetrics["TP"],tmetrics["FN"]],[tmetrics["FP"],tmetrics["TN"]]])
    fig,ax=plt.subplots(figsize=(6,5)); ax.imshow(mat,cmap="Blues")
    ax.set_xticks([0,1],labels=["Báo trùng","Cho đăng ký"])
    ax.set_yticks([0,1],labels=["Thật sự trùng","Người khác"])
    ax.set_xlabel("Kết quả hệ thống"); ax.set_ylabel("Nhãn dữ liệu")
    ax.set_title(f"Ma trận nhầm lẫn Test · ngưỡng {threshold:.4f}")
    for (i,j),v in np.ndenumerate(mat): ax.text(j,i,f"{v}\n({v/mat.sum()*100:.1f}%)",ha="center",va="center",fontsize=12)
    fig.tight_layout(); fig.savefig(OUT/"confusion_matrix_test.png",dpi=180,bbox_inches="tight"); plt.close(fig)
    sm={(r["split"],r["comparison"]):r for r in drows}
    vg,vi=sm[("validation","same_identity")],sm[("validation","different_identity")]
    tg,ti=sm[("test","same_identity")],sm[("test","different_identity")]
    pct=lambda x:"—" if x is None else f"{x*100:.2f}%"
    report=f"""# Thực nghiệm ngưỡng chống đăng ký trùng khuôn mặt

**Kết quả:** Hoàn tất thực nghiệm định lượng; ngưỡng ứng viên **{threshold:.12f}** được chọn và khóa trên Validation, sau đó đánh giá Test. **Chưa áp dụng ngưỡng vào ứng dụng.**

## Model và phương pháp
- Model Fine-tuned FINAL hiện tại; SHA-256: {MODEL_SHA}; kích thước {MODEL.stat().st_size:,} bytes; ONNX Runtime CPU; đầu ra 512D.
- Tiền xử lý: ảnh căn chỉnh 112×112 BGR; OpenCV scale 1/127.5, trừ mean 127.5, đổi BGR→RGB; embedding L2-normalize.
- Mỗi nhân viên gallery có đúng 5 embedding. Mỗi lần thử có 5 embedding mới. Với từng người trong gallery, tính cosine toàn bộ 5×5 rồi lấy MAX; chọn gallery có điểm cao nhất. Báo trùng nếu best score ≥ ngưỡng, khớp FaceDuplicateChecker.
- Mỗi split có 25 người trong gallery và 25 danh tính ứng viên mới. 12 lần thử không trùng crop/người; 300 lượt trùng và 300 lượt người mới mỗi split.
- Chọn ngưỡng duy nhất trên Validation bằng **max Youden J = TPR − FAR**; đồng hạng ưu tiên FAR thấp. Khóa tại threshold_lock.json trước khi trích xuất/chấm điểm Test. Không dùng Test chọn ngưỡng.
- Validation/Test: 50/50 danh tính tách biệt, giao = 0; ảnh được chọn giao = 0. Model hash và manifest hash được kiểm tra trước chạy.
- Model không huấn luyện lại; không sửa cấu hình/ngưỡng ứng dụng.

## Giới hạn dữ liệu
Nguồn là DigiFace-1M P1 tổng hợp, manifest {len(rows):,} ảnh thuộc 100 danh tính. Dataset không gắn nhãn năm tư thế enrollment nên phép thử mô phỏng đúng 5 vector và phép so khớp 5×5, nhưng không kiểm tra được năm góc chụp thực tế hay chất lượng camera. Pool P1 từng xuất hiện trong báo cáo nhận diện khám phá trước đây; Test lần này tách danh tính khỏi Validation nhưng không phải blind test mới hoàn toàn. Vì vậy các kết quả chỉ là **ứng viên nghiên cứu**, không chứng minh tỷ lệ lỗi trên nhân viên thật.

## Phân bố score MAX 5×5
| Split | Cùng người n / mean / median / P05 / P95 | Khác người n / mean / median / P95 / P99 |
|---|---|---|
| Validation | {vg['n']} / {vg['mean']:.4f} / {vg['median']:.4f} / {vg['p05']:.4f} / {vg['p95']:.4f} | {vi['n']} / {vi['mean']:.4f} / {vi['median']:.4f} / {vi['p95']:.4f} / {vi['p99']:.4f} |
| Test | {tg['n']} / {tg['mean']:.4f} / {tg['median']:.4f} / {tg['p05']:.4f} / {tg['p95']:.4f} | {ti['n']} / {ti['mean']:.4f} / {ti['median']:.4f} / {ti['p95']:.4f} / {ti['p99']:.4f} |

## Kết quả tại ngưỡng khóa {threshold:.8f}
| Split | Phát hiện trùng | Bỏ sót (FRR) | Báo trùng nhầm (FAR) | Đúng quyết định | Cảnh báo nhầm người | AUC |
|---|---|---|---|---|---:|---:|
| Validation | {vm['TP']}/{vm['positive_trials']} ({pct(vm['duplicate_recall_TPR'])}) | {vm['FN']}/{vm['positive_trials']} ({pct(vm['miss_rate_FRR'])}) | {vm['FP']}/{vm['unique_trials']} ({pct(vm['false_duplicate_rate_FAR'])}) | {vm['TP']+vm['TN']}/{vm['total_trials']} ({pct(vm['open_set_accuracy'])}) | {vm['wrong_identity_alerts']} | {vm['ROC_AUC']:.4f} |
| Test (khóa trước) | {tmetrics['TP']}/{tmetrics['positive_trials']} ({pct(tmetrics['duplicate_recall_TPR'])}) | {tmetrics['FN']}/{tmetrics['positive_trials']} ({pct(tmetrics['miss_rate_FRR'])}) | {tmetrics['FP']}/{tmetrics['unique_trials']} ({pct(tmetrics['false_duplicate_rate_FAR'])}) | {tmetrics['TP']+tmetrics['TN']}/{tmetrics['total_trials']} ({pct(tmetrics['open_set_accuracy'])}) | {tmetrics['wrong_identity_alerts']} | {tmetrics['ROC_AUC']:.4f} |

Test Wilson 95% theo lượt: TPR [{pct(tu['TPR_Wilson95'][0])}, {pct(tu['TPR_Wilson95'][1])}], FAR [{pct(tu['FAR_Wilson95'][0])}, {pct(tu['FAR_Wilson95'][1])}]. Bootstrap 95% gom cụm theo danh tính: TPR [{pct(tu['TPR_cluster_bootstrap95'][0])}, {pct(tu['TPR_cluster_bootstrap95'][1])}], FAR [{pct(tu['FAR_cluster_bootstrap95'][0])}, {pct(tu['FAR_cluster_bootstrap95'][1])}]. Số danh tính có ít nhất một lỗi trong 12 lượt: bỏ sót {tu['identity_any_miss']}/{tu['positive_identity_count']}, báo nhầm {tu['identity_any_false_alert']}/{tu['unique_identity_count']}; khoảng nhị thức chính xác theo người ở operating_point_validation_test.csv. Wilson theo lượt có thể lạc quan do các ảnh tổng hợp cùng danh tính phụ thuộc nhau.

## Tệp kết quả
- cosine_score_distributions.png — phân bố cùng/khác người.
- far_frr_by_threshold.png — FAR/FRR theo threshold.
- roc_validation_and_test.png — ROC; ngưỡng chỉ chọn trên Validation.
- confusion_matrix_test.png và confusion_matrix_test.csv — Test.
- threshold_sweep_validation.csv — sweep Validation 0.001.
- selected_threshold_validation_metrics.csv, operating_point_validation_test.csv.
- registration_trials_validation.csv, registration_trials_test.csv, pairwise_max_5x5_scores.csv.
- protocol_lock.json, threshold_lock.json, experiment_metadata.json, run_experiment.py.

## Quyết định áp dụng
Ngưỡng {threshold:.12f} chỉ là ứng viên được chọn theo Validation trên dữ liệu tổng hợp. Không ghi vào FaceDuplicateChecker, .env, model_profiles.json hay database. Trước khi triển khai cần thử trên tập mới hoàn toàn gồm nhiều phiên enrollment thật có quyền sử dụng, chia theo danh tính trước khi xem số liệu, và chốt mức FAR chấp nhận. Không thay threshold nhận diện chấm công.
"""
    (OUT/"REPORT_VI.md").write_text(report,encoding="utf-8")
    metadata={"state":"COMPLETED_EXPLORATORY_IDENTITY_DISJOINT","created_at_utc":datetime.now(timezone.utc).isoformat(),
              "model":{"profile":"finetuned","sha256":MODEL_SHA,"bytes":MODEL.stat().st_size,"provider":"CPUExecutionProvider",
                       "input":ii.shape,"output":oi.shape,"dimension":512,
                       "preprocessing":"BGR aligned 112; RGB conversion; scale 1/127.5 and mean 127.5; normalized float32 then renormalized on decoded vectors"},
              "dataset":{"name":"DigiFace-1M P1 synthetic","manifest_sha256":MANIFEST_SHA,"manifest_rows":len(rows),
                         "identity_count":100,"validation_identities":50,"test_identities":50,
                         "identity_overlap":0,"image_overlap":0,"sessions_per_identity":SESSIONS,
                         "gallery_size":25,"gallery_samples":5,"candidate_samples":5},
              "threshold":{"value":threshold,"selection":"max Youden J on Validation; tie lower FAR",
                           "test_scored_after_lock":True,"validation_metrics":vm,"validation_uncertainty":vu,
                           "test_metrics":tmetrics,"test_uncertainty":tu},
              "application_threshold_changed":False,"training_performed":False,
              "limitations":["P1 pool used in a prior exploratory recognition report; not first-use blind Test",
                             "synthetic DigiFace; no labeled enrollment poses; not real-person performance"]}
    save_json(OUT/"experiment_metadata.json",metadata)
    hashes={p.name:sha(p) for p in sorted(OUT.iterdir()) if p.is_file() and p.name!="artifact_sha256.json"}
    save_json(OUT/"artifact_sha256.json",hashes)
    print(json.dumps({"state":metadata["state"],"output":str(OUT),"threshold":threshold,
                      "validation":vm,"test":tmetrics,"test_uncertainty":tu,
                      "validation_images":len(vpaths),"test_images":len(tpaths),
                      "artifacts":sorted(hashes)},ensure_ascii=False,indent=2),flush=True)

if __name__=="__main__": main()
