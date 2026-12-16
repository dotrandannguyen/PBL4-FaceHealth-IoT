import argparse,csv,hashlib,json,os,sys,time
from collections import defaultdict,Counter
from datetime import datetime,timezone
from pathlib import Path
import cv2,numpy as np,onnxruntime as ort
sys.path.insert(0,str(APP/"AI"/"Recognition"))
import face_matching
from scipy.stats import beta,norm
import matplotlib.pyplot as plt

TRAIN=Path(r"C:\PBL4_ArcFace_Training")
APP=Path(r"C:\PBL4\source\DoAn_ChamCong_AI_Finetuned_Test")
OUT=Path(r"C:\PBL4\reports\attendance_threshold_20261216_run01")
RAW=TRAIN/"dataset"/"digiface"/"attendance_threshold_20261216_run01_raw"
ALIGNED=TRAIN/"dataset"/"digiface"/"attendance_threshold_20261216_run01_aligned"
MODEL=APP/"models"/"finetuned"/"iresnet50_arcface_final.onnx"
OLD=0.25919216871261597
GRID=np.round(np.arange(.15,1.001,.001),3)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def readj(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def jl(p):return [json.loads(x) for x in Path(p).read_text(encoding="utf-8-sig").splitlines() if x.strip()]
def dump(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
def writej(p,rs):
 with Path(p).open("w",encoding="utf-8") as f:
  for r in rs:f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n")
def csvout(p,rs,fields=None):
 if not rs:return
 with Path(p).open("w",encoding="utf-8-sig",newline="") as f:
  w=csv.DictWriter(f,fieldnames=fields or list(rs[0]),extrasaction="ignore");w.writeheader();w.writerows(rs)
def ci(x,n,one=False):
 if not n:return [None,None]
 a=.05
 return [0.0 if x==0 else float(beta.ppf(a if one else a/2,x,n-x+1)),
         1.0 if x==n else float(beta.ppf(1-a,x+1,n-x))]
def profile():
 d=readj(APP/"models"/"model_profiles.json");p=d["profiles"]["finetuned"]
 if d["default_profile"]!="finetuned" or float(p["threshold_reference"])!=OLD:raise ValueError("Active profile/old threshold mismatch.")
 if sha(MODEL)!=p["sha256"]:raise ValueError("Active model hash mismatch.")
 return {"name":"finetuned","sha256":sha(MODEL),"bytes":MODEL.stat().st_size,"path":str(MODEL)}
def rows_aligned():
 raw={(r["identity"],r["path"]):r for r in jl(RAW/"raw_manifest.jsonl")}
 out=[]
 for r in jl(ALIGNED/"preprocessing_manifest.jsonl"):
  x=raw[(r["identity"],r["source_rel"])];p=ALIGNED/r["processed_rel"]
  if not p.is_file() or (r["width"],r["height"])!=(112,112):raise ValueError("Bad aligned crop.")
  out.append({"identity":x["identity"],"source_id":int(x["source_identity_number"]),
   "split":x["split"],"role":x["role"],"source_image_index":int(x["source_image_index"]),
   "path":r["processed_rel"],"sha256":sha(p)})
 return sorted(out,key=lambda x:(x["split"],x["identity"],x["source_image_index"]))
def create_lock():
 pr=profile();rawlock=readj(RAW/"identity_split_lock.json")
 if rawlock.get("identity_overlap_with_prior_maps")!=0:raise ValueError("Old identity overlap found.")
 rows=rows_aligned();by=defaultdict(list)
 for r in rows:by[(r["split"],r["identity"])].append(r)
 galleries=[];sessions=[];elig=[]
 for (sp,ident),xs in sorted(by.items()):
  xs=sorted(xs,key=lambda x:x["source_image_index"]);role=xs[0]["role"];sid=xs[0]["source_id"]
  if role=="known":
   ok=len(xs)>=8
   elig.append({"split":sp,"identity":ident,"source_id":sid,"role":role,"aligned":len(xs),"eligible":ok})
   if ok:
    galleries.append({"split":sp,"identity":ident,"source_id":sid,"paths":[x["path"] for x in xs[:5]]})
    sessions.append({"session_id":f"{sp}_{ident}_known","split":sp,"identity":ident,"source_id":sid,
                     "truth":"KNOWN","paths":[x["path"] for x in xs[5:8]]})
  else:
   n=min(2,len(xs)//3);elig.append({"split":sp,"identity":ident,"source_id":sid,"role":role,"aligned":len(xs),"eligible":n>0})
   for i in range(n):
    sessions.append({"session_id":f"{sp}_{ident}_unknown_{i+1}","split":sp,"identity":ident,"source_id":sid,
                     "truth":"UNKNOWN","paths":[x["path"] for x in xs[i*3:i*3+3]]})
 for sp in ("validation","test"):
  gids={g["identity"] for g in galleries if g["split"]==sp}
  uids={s["identity"] for s in sessions if s["split"]==sp and s["truth"]=="UNKNOWN"}
  gp={p for g in galleries if g["split"]==sp for p in g["paths"]}
  qp={p for s in sessions if s["split"]==sp for p in s["paths"]}
  if gids&uids or gp&qp:raise ValueError("Gallery/query leakage.")
 csvout(OUT/"identity_eligibility.csv",elig)
 writej(OUT/"aligned_manifest.jsonl",rows);writej(OUT/"gallery_five_samples.jsonl",galleries);writej(OUT/"recognition_sessions.jsonl",sessions)
 counts={sp:{"gallery_ids":sum(g["split"]==sp for g in galleries),
  "known_sessions":sum(s["split"]==sp and s["truth"]=="KNOWN" for s in sessions),
  "unknown_ids":len({s["identity"] for s in sessions if s["split"]==sp and s["truth"]=="UNKNOWN"}),
  "unknown_sessions":sum(s["split"]==sp and s["truth"]=="UNKNOWN" for s in sessions)} for sp in ("validation","test")}
 t=float(os.environ.get("FACE_TEMPORAL_CONSISTENCY_THRESHOLD","0.60"))
 lock={"state":"LOCKED_BEFORE_ONNX_INFERENCE","locked_utc":datetime.now(timezone.utc).isoformat(),
  "raw_lock_sha256":sha(RAW/"identity_split_lock.json"),"raw_manifest_sha256":sha(RAW/"raw_manifest.jsonl"),
  "preprocess_manifest_sha256":sha(ALIGNED/"preprocessing_manifest.jsonl"),
  "aligned_manifest_sha256":sha(OUT/"aligned_manifest.jsonl"),
  "gallery_manifest_sha256":sha(OUT/"gallery_five_samples.jsonl"),
  "session_manifest_sha256":sha(OUT/"recognition_sessions.jsonl"),"model":pr,"old_threshold":OLD,
  "temporal_gate":t,"split_counts":counts,"threshold_rule":"Lowest 0.001 grid threshold with zero validation unknown identity clusters falsely accepted; maximise genuine acceptance subject to zero observed unknown false accepts.",
  "test_inference_before_threshold_lock":False,
  "method":"Exactly 5 separate gallery embeddings per known identity; cosine max over five; 3 query embeddings; all 3 pairwise scores >= temporal gate; choose sharpest of 3; threshold accepts score >= t.",
  "limitations":["DigiFace synthetic, fresh identity IDs but same P1 source/generator.",
   "Static crops grouped as 3-frame sessions; no video/timestamps to validate time freshness or 250 ms spacing.",
   "No real webcam, liveness, spoof, lighting, or employee performance claim."]}
 dump(OUT/"protocol_lock.json",lock)
 print(json.dumps({"phase":"lock","counts":counts,"aligned_images":len(rows),"sha256":lock["aligned_manifest_sha256"]},indent=2))
def embed(sp):
 lock=readj(OUT/"protocol_lock.json")
 if lock["state"]!="LOCKED_BEFORE_ONNX_INFERENCE" or sha(MODEL)!=lock["model"]["sha256"]:raise ValueError("Lock/model validation failed.")
 if sha(OUT/"recognition_sessions.jsonl")!=lock["session_manifest_sha256"]:raise ValueError("Session manifest changed.")
 rs={r["path"]:r for r in jl(OUT/"aligned_manifest.jsonl") if r["split"]==sp}
 ss=[s for s in jl(OUT/"recognition_sessions.jsonl") if s["split"]==sp]
 gg=[g for g in jl(OUT/"gallery_five_samples.jsonl") if g["split"]==sp]
 paths=sorted({p for g in gg for p in g["paths"]}|{p for s in ss for p in s["paths"]})
 from src.evaluation.runner import _read_blob
 opt=ort.SessionOptions();opt.intra_op_num_threads=2;opt.inter_op_num_threads=1;opt.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL;opt.log_severity_level=3
 opt.add_session_config_entry("session.intra_op.allow_spinning","0");opt.add_session_config_entry("session.inter_op.allow_spinning","0")
 sess=ort.InferenceSession(str(MODEL),sess_options=opt,providers=["CPUExecutionProvider"]);name=sess.get_inputs()[0].name
 em={};tic=time.perf_counter()
 for i in range(0,len(paths),16):
  chunk=paths[i:i+16];blob=np.concatenate([_read_blob(ALIGNED/p,rs[p]["sha256"]) for p in chunk]).astype(np.float32)
  y=np.asarray(sess.run(None,{name:blob})[0],dtype=np.float32)
  if y.shape!=(len(chunk),512) or not np.isfinite(y).all():raise ValueError("Invalid model output.")
  n=np.linalg.norm(y,axis=1);y=y/n[:,None]
  if not np.allclose(np.linalg.norm(y,axis=1),1,atol=1e-5):raise ValueError("L2 check failed.")
  em.update({p:v.astype(np.float32) for p,v in zip(chunk,y,strict=True)})
  if i%800==0:print(f"{sp}: {min(i+16,len(paths))}/{len(paths)} embeddings",flush=True)
 cache=OUT/f"{sp}_embeddings.npz";np.savez_compressed(cache,paths=np.array(list(em),dtype="U"),vectors=np.stack(list(em.values())))
 dump(OUT/f"{sp}_embedding_cache.json",{"count":len(em),"dim":512,"l2_normalized":True,"model_sha256":sha(MODEL),
  "cache_sha256":sha(cache),"seconds":time.perf_counter()-tic,"provider":"CPUExecutionProvider","threads":2})
 return em
def score(sp,em):
 lock=readj(OUT/"protocol_lock.json");gallery={}
 for g in jl(OUT/"gallery_five_samples.jsonl"):
  if g["split"]==sp:
   if len(g["paths"])!=5:raise ValueError("Gallery sample count is not five.")
   gallery[g["identity"]]=np.stack([em[p] for p in g["paths"]])
 results=[]
 for s in jl(OUT/"recognition_sessions.jsonl"):
  if s["split"]!=sp:continue
  v=[em[p] for p in s["paths"]]
  temporal=[float(np.dot(v[i],v[j])) for i in range(3) for j in range(i+1,3)]
  sharp=[]
  for p in s["paths"]:
   im=cv2.imread(str(ALIGNED/p),cv2.IMREAD_COLOR)
   gray=cv2.cvtColor(cv2.resize(im,(128,160)),cv2.COLOR_BGR2GRAY)
   sharp.append(float(cv2.Laplacian(gray,cv2.CV_64F).var()))
  reason="BLUR" if min(sharp)<20 else "INCONSISTENT" if min(temporal)<lock["temporal_gate"] else ""
  if reason:
   results.append({"session_id":s["session_id"],"split":sp,"truth":s["truth"],"identity":s["identity"],
    "source_id":s["source_id"],"status":"NO_DECISION","reason":reason,"score":None,"best_id":None,
    "true_score":None,"impostor_score":None,"min_temporal":min(temporal),"min_sharpness":min(sharp)})
   continue
  k=int(np.argmax(sharp));q=v[k]
  scores={i:float(face_matching.max_sample_similarity(q,mat)) for i,mat in gallery.items()}
  best=max(scores,key=scores.get);top=scores[best]
  true=scores.get(s["identity"]) if s["truth"]=="KNOWN" else None
  other=max((z for i,z in scores.items() if i!=s["identity"]),default=None)
  results.append({"session_id":s["session_id"],"split":sp,"truth":s["truth"],"identity":s["identity"],
   "source_id":s["source_id"],"status":"SCORED","reason":"","score":top,"best_id":best,
   "true_score":true,"impostor_score":other,"min_temporal":min(temporal),"min_sharpness":min(sharp)})
 return results
def pred(r,t):
 if r["status"]!="SCORED":return "NO_DECISION"
 return r["best_id"] if r["score"]>=t else "UNKNOWN"
def metr(rs,t):
 k=[r for r in rs if r["truth"]=="KNOWN"];u=[r for r in rs if r["truth"]=="UNKNOWN"]
 kp=[(r,pred(r,t)) for r in k];up=[(r,pred(r,t)) for r in u]
 kg=[(r,p) for r,p in kp if r["status"]=="SCORED"];ug=[(r,p) for r,p in up if r["status"]=="SCORED"]
 correct=sum(p==r["identity"] for r,p in kp)
 mis=sum(p not in {"UNKNOWN","NO_DECISION",r["identity"]} for r,p in kp)
 rejected=sum(p=="UNKNOWN" for r,p in kg)
 fa=sum(p not in {"UNKNOWN","NO_DECISION"} for r,p in up)
 falseids={r["identity"] for r,p in up if p not in {"UNKNOWN","NO_DECISION"}}
 uid={r["identity"] for r in u}
 ur=sum(p=="UNKNOWN" for r,p in up)
 n=len(rs)
 return {"threshold":float(t),"n_sessions":n,"n_known":len(k),"n_unknown":len(u),
  "n_known_gate_pass":len(kg),"n_unknown_gate_pass":len(ug),"no_decision":sum(r["status"]!="SCORED" for r in rs),
  "coverage":(len(kg)+len(ug))/n if n else None,"accuracy":(correct+ur)/n if n else None,
  "known_correct":correct,"known_identification_rate":correct/len(k) if k else None,
  "FNIR_count":len(k)-correct,"FNIR":(len(k)-correct)/len(k) if k else None,
  "FNIR_ci95":ci(len(k)-correct,len(k)),
  "misidentified_known":mis,"misidentification_rate_all_known":mis/len(k) if k else None,
  "misidentification_rate_gate_pass":mis/len(kg) if kg else None,
  "FRR_count_gate_pass":rejected,"FRR":rejected/len(kg) if kg else None,"FRR_ci95":ci(rejected,len(kg)),
  "unknown_false_accept_attempts":fa,"FAR_attempt":fa/len(u) if u else None,
  "FAR_gate_pass":fa/len(ug) if ug else None,"unknown_correct_reject":ur,
  "unknown_rejection_rate":ur/len(u) if u else None,
  "unknown_identity_count":len(uid),"false_accept_identity_count":len(falseids),
  "FPIR_identity":len(falseids)/len(uid) if uid else None,"FPIR_ci95":ci(len(falseids),len(uid)),
  "FPIR_upper95_one_sided":ci(len(falseids),len(uid),True)[1] if uid else None}
def val_phase():
 lock=readj(OUT/"protocol_lock.json")
 if sha(OUT/"aligned_manifest.jsonl")!=lock["aligned_manifest_sha256"]:raise ValueError("Aligned lock changed.")
 em=embed("validation");rs=score("validation",em);csvout(OUT/"validation_attempt_scores.csv",rs)
 rows=[]
 candidates=sorted(set(map(float,GRID.tolist()+[OLD,.30,.3232794404029846,.35,.40,.45,.50,.55,.60])))
 for t in candidates:rows.append(metr(rs,t))
 csvout(OUT/"threshold_sweep_validation.csv",rows)
 feasible=[r for r in rows if r["false_accept_identity_count"]==0 and r["unknown_identity_count"]>0]
 if not feasible:raise RuntimeError("No threshold achieves zero observed unknown-ID false accepts.")
 new=min(r["threshold"] for r in feasible);selected=metr(rs,new);old=metr(rs,OLD)
 freeze={"state":"THRESHOLD_LOCKED_FROM_VALIDATION_BEFORE_TEST_INFERENCE","locked_utc":datetime.now(timezone.utc).isoformat(),
  "threshold":new,"old_threshold":OLD,"selection_rule":lock["threshold_rule"],
  "model_sha256":sha(MODEL),"protocol_lock_sha256":sha(OUT/"protocol_lock.json"),
  "validation_sessions_sha256":lock["session_manifest_sha256"],"validation_scores_sha256":sha(OUT/"validation_attempt_scores.csv"),
  "validation_sweep_sha256":sha(OUT/"threshold_sweep_validation.csv"),"test_used_for_selection":False,
  "validation_selected_metrics":selected,"validation_old_metrics":old,
  "validation_one_sided_upper95":ci(selected["false_accept_identity_count"],selected["unknown_identity_count"],True)[1],
  "warning":"Validation has 210 independent unknown identity clusters; a zero-false-accept result has a one-sided exact 95% upper bound around 1.42% on this synthetic sample only."}
 dump(OUT/"threshold_lock.json",freeze)
 print(json.dumps({"locked_threshold":new,"validation_metrics":selected,"old_threshold_metrics":old},ensure_ascii=False,indent=2))
def test_phase():
 lock=readj(OUT/"protocol_lock.json");freeze=readj(OUT/"threshold_lock.json")
 if freeze.get("state")!="THRESHOLD_LOCKED_FROM_VALIDATION_BEFORE_TEST_INFERENCE" or freeze["test_used_for_selection"] is not False:raise ValueError("Threshold lock missing.")
 if sha(MODEL)!=freeze["model_sha256"]:raise ValueError("Model changed after Validation.")
 em=embed("test");rs=score("test",em);new=float(freeze["threshold"])
 oldm=metr(rs,OLD);newm=metr(rs,new)
 csvout(OUT/"test_attempt_scores.csv",rs)
 for name,t in [("old",OLD),("new",new)]:
  ps=[]
  for r in rs:ps.append({**r,"threshold":t,"prediction":pred(r,t),
   "correct":int(pred(r,t)==r["identity"] if r["truth"]=="KNOWN" else pred(r,t)=="UNKNOWN")})
  csvout(OUT/f"test_predictions_{name}.csv",ps)
 comp=[]
 for n,m in [("old",oldm),("new",newm)]:
  comp.append({"threshold_type":n,"threshold":m["threshold"],"accuracy":m["accuracy"],
   "known_identification_rate":m["known_identification_rate"],"FAR_attempt":m["FAR_attempt"],
   "FPIR_identity":m["FPIR_identity"],"FPIR_upper95_one_sided":m["FPIR_upper95_one_sided"],
   "FRR":m["FRR"],"FNIR":m["FNIR"],"misidentification_rate":m["misidentification_rate_all_known"],
   "coverage":m["coverage"],"no_decision":m["no_decision"],"n_known":m["n_known"],"n_unknown":m["n_unknown"],
   "unknown_identity_count":m["unknown_identity_count"]})
 csvout(OUT/"test_metrics_old_vs_new.csv",comp)
 confusion(rs,OLD,"old");confusion(rs,new,"new")
 charts(rs,oldm,newm,readj(OUT/"threshold_sweep_validation.csv") if False else None,new)
 result={"state":"TEST_EVALUATED_AFTER_VALIDATION_LOCK","test_used_for_selection":False,
  "new_threshold_applied_to_application":False,"model_sha256":sha(MODEL),
  "protocol_lock_sha256":sha(OUT/"protocol_lock.json"),"threshold_lock_sha256":sha(OUT/"threshold_lock.json"),
  "test_old_threshold":oldm,"test_new_threshold":newm}
 dump(OUT/"test_metrics.json",result);report(lock,freeze,oldm,newm)
 print(json.dumps({"state":result["state"],"old":oldm,"new":newm,"files":sorted(p.name for p in OUT.iterdir() if p.is_file())},ensure_ascii=False,indent=2))
def confusion(rs,t,name):
 cols=["correct_known","wrong_identity","rejected_unknown","no_decision"];out=[]
 for truth in ("KNOWN","UNKNOWN"):
  c=Counter()
  for r in rs:
   if r["truth"]!=truth:continue
   p=pred(r,t)
   if p=="NO_DECISION":c["no_decision"]+=1
   elif truth=="KNOWN" and p==r["identity"]:c["correct_known"]+=1
   elif p=="UNKNOWN":c["rejected_unknown"]+=1
   else:c["wrong_identity"]+=1
  out.append({"truth":truth,**{x:c[x] for x in cols}})
 csvout(OUT/f"test_confusion_matrix_{name}.csv",out,["truth",*cols])
 return out
def charts(rs,oldm,newm,unused,new):
 plt.rcParams["font.family"]="Segoe UI"
 scored=[r for r in rs if r["status"]=="SCORED"]
 fig,ax=plt.subplots(figsize=(10,6));bins=np.linspace(-1,1,81)
 for arr,label,col in [
  ([r["true_score"] for r in scored if r["truth"]=="KNOWN" and r["true_score"] is not None],"Cùng người: true MAX 5 mẫu","seagreen"),
  ([r["impostor_score"] for r in scored if r["truth"]=="KNOWN" and r["impostor_score"] is not None],"Khác người: best impostor","darkorange"),
  ([r["score"] for r in scored if r["truth"]=="UNKNOWN"],"Người lạ: best MAX gallery","firebrick")]:
  if arr:ax.hist(arr,bins=bins,density=True,histtype="step",linewidth=2,label=label,color=col)
 ax.axvline(OLD,color="black",linestyle="--",label=f"Ngưỡng cũ {OLD:.4f}");ax.axvline(new,color="navy",linestyle="-.",label=f"Ngưỡng mới {new:.3f}")
 ax.set(xlabel="Cosine similarity",ylabel="Mật độ",title="Phân bố cosine trên Test độc lập");ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(OUT/"test_cosine_distributions.png",dpi=160);plt.close(fig)
 sweep=jl(OUT/"threshold_sweep_validation.csv")
 fig,ax=plt.subplots(figsize=(10,6))
 for key,label,col in [("FPIR_identity","FPIR theo danh tính","firebrick"),("FRR","FRR qua cổng","darkorange"),("FNIR","FNIR","royalblue")]:
  ax.plot([x["threshold"] for x in sweep],[x[key] for x in sweep],label=label,color=col)
 ax.axvline(OLD,color="black",linestyle="--",label="Ngưỡng cũ");ax.axvline(new,color="navy",linestyle="-.",label="Ngưỡng được khóa")
 ax.set(xlabel="Ngưỡng cosine",ylabel="Tỷ lệ",title="Validation: false accept và false reject",ylim=(0,1));ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(OUT/"validation_threshold_sweep.png",dpi=160);plt.close(fig)
 roc=[];thresholds=sorted(set(map(float,GRID.tolist()+[OLD,new])))
 for t in thresholds:
  m=metr(rs,t);roc.append({"threshold":t,"TPR_known_correct":m["known_identification_rate"],"FPR_FPIR_identity":m["FPIR_identity"],"FNR_FNIR":m["FNIR"]})
 csvout(OUT/"test_roc_det_points.csv",roc)
 fig,ax=plt.subplots(figsize=(7,7));ax.plot([x["FPR_FPIR_identity"] for x in roc],[x["TPR_known_correct"] for x in roc],color="royalblue",label="Test ROC")
 for t,label,col in [(OLD,"Ngưỡng cũ","black"),(new,"Ngưỡng mới","darkorange")]:
  m=metr(rs,t);ax.scatter(m["FPIR_identity"],m["known_identification_rate"],label=label,color=col)
 ax.plot([0,1],[0,1],":",color="gray");ax.set(xlabel="FPIR theo danh tính",ylabel="Tỷ lệ nhận đúng known",title="ROC open-set Test");ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(OUT/"test_open_set_roc.png",dpi=160);plt.close(fig)
 from scipy.stats import norm as nrm
 eps=1e-4;fig,ax=plt.subplots(figsize=(7,7))
 ax.plot(nrm.ppf(np.clip([x["FPR_FPIR_identity"] for x in roc],eps,1-eps)),
         nrm.ppf(np.clip([x["FNR_FNIR"] for x in roc],eps,1-eps)),color="purple")
 for t,label,col in [(OLD,"Ngưỡng cũ","black"),(new,"Ngưỡng mới","darkorange")]:
  m=metr(rs,t);ax.scatter(nrm.ppf(np.clip(m["FPIR_identity"],eps,1-eps)),nrm.ppf(np.clip(m["FNIR"],eps,1-eps)),label=label,color=col)
 ax.set(xlabel="FPIR (probit)",ylabel="FNIR (probit)",title="DET open-set Test");ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(OUT/"test_open_set_det.png",dpi=160);plt.close(fig)
 cms=[confusion(rs,OLD,"old"),confusion(rs,new,"new")]
 cols=["correct_known","wrong_identity","rejected_unknown","no_decision"]
 fig,axs=plt.subplots(1,2,figsize=(11,4.5))
 for ax,cm,title in zip(axs,cms,["Ngưỡng cũ","Ngưỡng mới"],strict=True):
  a=np.asarray([[r[c] for c in cols] for r in cm]);ax.imshow(a,cmap="Blues",aspect="auto")
  ax.set_xticks(range(4),["Đúng người","Nhận nhầm","Từ chối","Thử lại"],rotation=20,ha="right")
  ax.set_yticks([0,1],["Known","Unknown"]);ax.set_title(title)
  for i in range(2):
   for j in range(4):ax.text(j,i,str(int(a[i,j])),ha="center",va="center")
 fig.suptitle("Ma trận kết quả trên Test");fig.tight_layout();fig.savefig(OUT/"test_confusion_matrix.png",dpi=160);plt.close(fig)
def pct(v):return "N/A" if v is None else f"{v*100:.3f}%"
def report(lock,tl,oldm,newm):
 lines=["# Thực nghiệm ngưỡng nhận diện khuôn mặt Fine-tuned cho chấm công","",
 "**Trạng thái:** Test đánh giá sau khi khóa threshold trên Validation. Threshold mới chưa áp dụng vào ứng dụng.",
 f"**Ngày:** {datetime.now().strftime('%d/%m/%Y')}","",
 "## Tóm tắt","",
 f"- Model Fine-tuned FINAL; SHA-256 {lock['model']['sha256']}; không huấn luyện lại.",
 f"- Ngưỡng hiện hành: {OLD:.12f}. Ngưỡng ứng viên được chọn: {tl['threshold']:.3f}.",
 f"- Temporal gate giữ ở {lock['temporal_gate']:.2f}; gallery 5 embedding, MAX cosine, query 3 ảnh, chọn ảnh sắc nét nhất.",
 "- Ngưỡng chống trùng enrollment 0.529791 không được áp dụng cho chấm công.",
 "- Không sửa model_profiles, threshold, launcher, database hay mã vận hành.","",
 "## Kết quả lịch sử cần đối chiếu","",
 "- Ngưỡng Fine-tuned cũ 0,2591921687 đã được chọn từ validation. Báo cáo P1 cũ (đã xem trước đây) ghi FAR 42,965%, FRR 1,583%, nhận nhầm danh tính 2,771%, open-set accuracy 76,219% trên 3.537 known và 3.582 unknown probes.",
 "- Kết quả cũ dùng gallery một ảnh/person và không mô phỏng temporal gate 3 khung; vì vậy chỉ là bối cảnh lịch sử, không so trực tiếp với Test hiện tại. Báo cáo hiện tại so ngưỡng cũ và mới trên cùng protocol 5 mẫu/3 khung.",
 "",
 "## Dữ liệu và mô phỏng","",
 "- DigiFace-1M P1 tổng hợp. Source identity mới không giao với 200 identity trước đây; Validation và Test tách identity.",
 "- Mỗi split có 40 known và 210 unknown identities theo protocol đã khóa. Known có 5 ảnh gallery và 3 query; unknown có tối đa hai truy vấn 3 ảnh.",
 "- Ảnh được căn chỉnh SCRFD DET640, ngưỡng phát hiện 0.50, 5 landmark, 112×112; inference ONNX chạy một lần/ảnh, L2 normalize 512D, cache theo split.",
 "- Mỗi bộ ba kiểm tra cosine cả ba cặp ≥0.60; sharpness tối thiểu 20; lấy khung sắc nét nhất; nhận theo MAX cosine trên năm ảnh/person.",
 "- Tập Test chỉ được suy luận sau khi threshold lock được tạo từ Validation; không dùng Test để chọn ngưỡng.","",
 "## Test: so sánh ngưỡng cũ và mới","",
 "| Threshold | Accuracy | Known ID rate | FAR theo lượt | FPIR theo danh tính | FRR qua gate | FNIR | Nhận nhầm known | Coverage |",
 "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
 for name,m in [("Cũ",oldm),("Mới",newm)]:
  lines.append(f"| {name} ({m['threshold']:.3f}) | {pct(m['accuracy'])} | {pct(m['known_identification_rate'])} | {pct(m['FAR_attempt'])} | {pct(m['FPIR_identity'])} | {pct(m['FRR'])} | {pct(m['FNIR'])} | {pct(m['misidentification_rate_all_known'])} | {pct(m['coverage'])} |")
 v=tl["validation_selected_metrics"]
 lines += ["","## Quy tắc chọn","",
 "- Chọn threshold thấp nhất trên lưới 0.001 có 0 unknown identity cluster bị nhận nhầm trên Validation, tức giữ recall cao nhất dưới điều kiện không có false accept quan sát được.",
 f"- Validation: FPIR identity {pct(v['FPIR_identity'])}; cận trên exact một phía 95% {pct(tl['validation_one_sided_upper95'])}.",
 "- Với 210 unknown identity clusters và 0 false accept, cận trên một phía exact 95% xấp xỉ 1,42% trên benchmark tổng hợp; mẫu không đủ để chứng nhận FAR <1%.","",
 "## Định nghĩa","",
 "- FAR theo lượt = số unknown sessions nhận thành bất kỳ người nào / tổng unknown sessions.",
 "- FPIR theo danh tính = unknown identities có ít nhất một lần được nhận thành người trong gallery / unknown identities; CI exact theo người.",
 "- FRR = known được từ chối UNKNOWN / known sessions qua gate. FNIR = known sessions không nhận đúng, kể cả bị từ chối, nhận nhầm hoặc NO_DECISION.",
 "- Accuracy tính known đúng và unknown bị từ chối đúng; NO_DECISION không tính đúng. Coverage báo riêng. Nhận nhầm danh tính là accepted nhưng sai employee.","",
 "## Giới hạn","",
 "- Ảnh tĩnh không có video/time stamp: gate cosine ba ảnh được mô phỏng, nhưng chưa xác minh frame mới cách nhau 250ms hay hành vi camera liên tục.",
 "- Kết quả synthetic-to-synthetic; không đánh giá camera webcam, người thật, ánh sáng, spoof/liveness hoặc hiệu năng trên nhân viên. Không tuyên bố AI đủ điều kiện ghi công.",
 "- Nếu cần FAR dưới 1% có độ tin cậy, cần nhiều unknown identity clusters hơn và tập video/người thật có quyền sử dụng.","",
 "## Đầu ra","",
 "- threshold_sweep_validation.csv; validation_attempt_scores.csv; threshold_lock.json.",
 "- test_metrics_old_vs_new.csv; test_attempt_scores.csv; test_predictions_old.csv; test_predictions_new.csv.",
 "- test_confusion_matrix.png và các CSV; test_cosine_distributions.png; validation_threshold_sweep.png; test_open_set_roc.png; test_open_set_det.png.",
 "- validation_embeddings.npz và test_embeddings.npz có SHA-256 kèm file JSON cache."]
 Path(OUT/"BAO_CAO_NGUONG_NHAN_DIEN_VI.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
def main():
 p=argparse.ArgumentParser();p.add_argument("--phase",choices=["lock","validation","test"],required=True);a=p.parse_args()
 OUT.mkdir(parents=True,exist_ok=True)
 if a.phase=="lock":create_lock()
 elif a.phase=="validation":val_phase()
 else:test_phase()
if __name__=="__main__":main()
