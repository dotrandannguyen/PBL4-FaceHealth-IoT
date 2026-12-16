import csv,json,hashlib
from pathlib import Path
from scipy.stats import beta
OUT=Path(r"C:\PBL4\reports\attendance_threshold_20261216_run01")
def cp(x,n):
 if n<=0:return (None,None,None)
 lo=0.0 if x==0 else float(beta.ppf(0.025,x,n-x+1))
 hi=1.0 if x==n else float(beta.ppf(0.975,x+1,n-x))
 upper=1.0 if x==n else float(beta.ppf(0.95,x+1,n-x))
 return lo,hi,upper
lock=json.loads((OUT/"threshold_lock.json").read_text(encoding="utf-8"))
test=json.loads((OUT/"test_metrics.json").read_text(encoding="utf-8"))
rows=[]
for split,variants in [("Validation",[("old",lock["validation_old_metrics"]),("candidate",lock["validation_selected_metrics"])]),("Test",[("old",test["test_old_threshold"]),("candidate",test["test_new_threshold"])])]:
 for name,m in variants:
  vals=[("FPIR_identity",m["false_accept_identity_count"],m["unknown_identity_count"],"Unknown identity clusters; independent unit"),
   ("Known_identification_rate",m["known_correct"],m["n_known"],"One session per known identity"),
   ("FNIR",m["FNIR_count"],m["n_known"],"Known sessions not correctly identified; includes no decision"),
   ("FRR_gate_pass",m["FRR_count_gate_pass"],m["n_known_gate_pass"],"Conditional on known session passing gates; denominator is small"),
   ("Known_misidentification_rate",m["misidentified_known"],m["n_known"],"Known identity assigned to wrong enrolled identity")]
  for metric,x,n,note in vals:
   lo,hi,upper=cp(x,n)
   rows.append({"split":split,"threshold_type":name,"threshold":m["threshold"],"metric":metric,"numerator":x,"denominator":n,
    "rate":x/n if n else None,"exact_95_two_sided_lower":lo,"exact_95_two_sided_upper":hi,"exact_95_one_sided_upper":upper,"note":note})
with (OUT/"confidence_intervals_exact.csv").open("w",encoding="utf-8-sig",newline="") as f:
 w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
sweep=list(csv.DictReader((OUT/"threshold_sweep_validation.csv").open(encoding="utf-8-sig")))
for r in sweep:
 defs=[("FNIR","FNIR_count","n_known"),("FRR","FRR_count_gate_pass","n_known_gate_pass"),("FPIR_identity","false_accept_identity_count","unknown_identity_count")]
 for key,nk,dk in defs:
  x=int(r[nk]);n=int(r[dk]);lo,hi,upper=cp(x,n)
  r[key+"_ci95_exact"]=[lo,hi]
  if key=="FPIR_identity":r["FPIR_upper95_one_sided_exact"]=upper
fields=list(sweep[0])
with (OUT/"validation_threshold_sweep_exact_ci.csv").open("w",encoding="utf-8-sig",newline="") as f:
 w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(sweep)
gate=[]
for split,filename in [("Validation","validation_attempt_scores.csv"),("Test","test_attempt_scores.csv")]:
 data=list(csv.DictReader((OUT/filename).open(encoding="utf-8-sig")))
 for truth in ("KNOWN","UNKNOWN"):
  xs=[r for r in data if r["truth"]==truth]
  no=[r for r in xs if r["status"]!="SCORED"]
  reasons={}
  for x in no:reasons[x["reason"]]=reasons.get(x["reason"],0)+1
  gate.append({"split":split,"truth":truth,"sessions":len(xs),"gate_pass":len(xs)-len(no),"no_decision":len(no),
   "blur":reasons.get("BLUR",0),"inconsistent_frames":sum(v for k,v in reasons.items() if "INCONSISTENT" in k),
   "other_no_decision":sum(v for k,v in reasons.items() if k!="BLUR" and "INCONSISTENT" not in k),"identity_count":len({x["identity"] for x in xs})})
with (OUT/"recognition_gate_coverage.csv").open("w",encoding="utf-8-sig",newline="") as f:
 w=csv.DictWriter(f,fieldnames=list(gate[0]));w.writeheader();w.writerows(gate)
print(json.dumps({"ci_rows":len(rows),"validation_sweep_rows":len(sweep),"gate":gate},ensure_ascii=False,indent=2))
