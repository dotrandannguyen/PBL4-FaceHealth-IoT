from __future__ import annotations
import hashlib, json, random, shutil, sys, zipfile, io
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image

TRAIN=Path(r"C:\PBL4_ArcFace_Training")
BASE=TRAIN/"dataset"/"digiface"
TARGET=BASE/"attendance_threshold_20261216_run01_raw"
STAGE=BASE/".attendance_threshold_20261216_run01_raw.staging"
COUNT=960
IMAGES_PER_ID=16
SEED=20261216
MAX_RANGE=2*1024**3
sys.path.insert(0,str(TRAIN))
from src.data.digiface import HttpRangeReader,DIGIFACE_PART_P1_72_URL,_index_archive,_safe_member_name,R_UDA_URL,MAX_IMAGE_BYTES

def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha_file(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def readj(p): return json.loads(p.read_text(encoding="utf-8-sig"))

def prior_data():
 used=set(); hashes=set(); sources=[]
 for p in sorted(BASE.rglob("identity_map.json")):
  try: m=readj(p)
  except Exception: continue
  got={int(v["source_identity_number"]) for v in m.values()
       if isinstance(v,dict) and v.get("source_identity_number") is not None}
  if got: used |= got; sources.append({"path":str(p),"identity_count":len(got)})
 for p in sorted(BASE.rglob("*.jsonl")):
  if p.name not in {"raw_manifest.jsonl","test_manifest.jsonl","train_manifest.jsonl","validation_manifest.jsonl"}: continue
  try:
   for line in p.read_text(encoding="utf-8-sig").splitlines():
    if not line.strip(): continue
    row=json.loads(line)
    if row.get("source_identity_number") is not None: used.add(int(row["source_identity_number"]))
    if row.get("sha256"): hashes.add(row["sha256"])
    if row.get("source_sha256"): hashes.add(row["source_sha256"])
  except Exception: continue
 return used,hashes,sources

def main():
 accept=readj(TRAIN/"reports"/"digiface_ruda_acceptance.json")
 if accept.get("agreement_name")!="Microsoft Research Use of Data Agreement v1.0" or "non-commercial" not in accept.get("scope","").lower():
  raise PermissionError("Recorded non-commercial R-UDA acceptance is required.")
 if TARGET.exists() or STAGE.exists(): raise FileExistsError("Target/staging exists; preserve it.")
 used,old_hashes,map_sources=prior_data()
 if len(used)<200: raise RuntimeError(f"Prior identity audit found only {len(used)} source IDs.")
 if shutil.disk_usage(BASE).free<6*1024**3: raise OSError("Insufficient free space for safe raw and aligned working data.")
 reader=HttpRangeReader(DIGIFACE_PART_P1_72_URL,max_range_bytes=MAX_RANGE)
 try:
  with zipfile.ZipFile(reader,"r") as zf:
   files=_index_archive(zf)
   available=sorted(i for i,es in files.items() if 0<=i<=1999 and len(es)>=IMAGES_PER_ID)
   eligible=[i for i in available if i not in used]
   if len(eligible)<COUNT: raise RuntimeError(f"Only {len(eligible)} fresh source IDs remain.")
   selected=sorted(random.Random(SEED).sample(eligible,COUNT))
   perm=random.Random(SEED+1).sample(selected,len(selected))
   val_known=set(perm[:80]); val_unknown=set(perm[80:480])
   test_known=set(perm[480:560]); test_unknown=set(perm[560:960])
   roles={}
   for i in val_known: roles[i]=("validation","known")
   for i in val_unknown: roles[i]=("validation","unknown")
   for i in test_known: roles[i]=("test","known")
   for i in test_unknown: roles[i]=("test","unknown")
   if len(roles)!=COUNT or val_known&val_unknown or test_known&test_unknown: raise AssertionError("Split overlap")
   STAGE.mkdir(parents=True)
   raw=STAGE/"raw"; raw.mkdir()
   rows=[]; idmap={}; hashes=set(); payload_bytes=0
   for n,source_id in enumerate(selected,1):
    pseudo=f"fresh_{n:04d}"; split,role=roles[source_id]
    entries=sorted(files[source_id],key=lambda x:_safe_member_name(x.filename)[2])
    chosen=sorted(random.Random(SEED ^ (source_id*1000003)).sample(entries,IMAGES_PER_ID),
                  key=lambda x:_safe_member_name(x.filename)[2])
    idmap[pseudo]={"source_identity_number":source_id,"split":split,"role":role}
    for seq,info in enumerate(chosen,1):
     parsed=_safe_member_name(info.filename)
     if parsed is None or parsed[1]!=source_id: raise AssertionError("ZIP index mismatch")
     with zf.open(info,"r") as stream: payload=stream.read(MAX_IMAGE_BYTES+1)
     if len(payload)!=info.file_size or len(payload)>MAX_IMAGE_BYTES: raise ValueError(f"Invalid image: {info.filename}")
     with Image.open(io.BytesIO(payload)) as im: im.verify()
     with Image.open(io.BytesIO(payload)) as im:
      im.load(); w,h=im.size
     if w<=0 or h<=0: raise ValueError(f"Invalid image dimensions: {info.filename}")
     digest=sha_bytes(payload)
     if digest in old_hashes or digest in hashes: raise ValueError(f"Prior/within-run byte duplicate: {info.filename}")
     hashes.add(digest); payload_bytes+=len(payload)
     rel=f"{pseudo}/img_{seq:02d}.png"; dest=raw/rel; dest.parent.mkdir(parents=True,exist_ok=True)
     with dest.open("xb") as out: out.write(payload)
     rows.append({"identity":pseudo,"path":rel,"source_rel":info.filename,
      "source_identity_number":source_id,"source_image_index":parsed[2],"split":split,"role":role,
      "sha256":digest,"width":w,"height":h})
    if n%100==0: print(f"Copied {n}/{COUNT} fresh identities",flush=True)
  manifest=STAGE/"raw_manifest.jsonl"
  with manifest.open("x",encoding="utf-8") as f:
   for row in sorted(rows,key=lambda x:(x["identity"],x["path"])):
    f.write(json.dumps(row,ensure_ascii=False,sort_keys=True)+"\n")
  (STAGE/"identity_map.json").write_text(json.dumps(idmap,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
  lock={"state":"IDENTITY_SPLIT_LOCKED_BEFORE_PREPROCESSING_AND_MODEL_INFERENCE",
   "created_at_utc":datetime.now(timezone.utc).isoformat(),"seed":SEED,"identity_count":COUNT,
   "images_per_identity":IMAGES_PER_ID,"validation_known_identities":80,"validation_unknown_identities":400,
   "test_known_identities":80,"test_unknown_identities":400,
   "prior_source_identity_count":len(used),"prior_identity_maps":map_sources,
   "identity_overlap_with_all_prior_digiface_maps":0,"selected_source_identity_numbers":selected,
   "validation_known_source_ids":sorted(val_known),"validation_unknown_source_ids":sorted(val_unknown),
   "test_known_source_ids":sorted(test_known),"test_unknown_source_ids":sorted(test_unknown),
   "raw_image_count":len(rows),"raw_payload_bytes":payload_bytes,"raw_manifest_sha256":sha_file(manifest),
   "source":"Official Microsoft DigiFace-1M P1 synthetic shard","source_url":DIGIFACE_PART_P1_72_URL,
   "etag":reader.etag,"archive_bytes":reader.size,"range_bytes_received":reader.bytes_received,
   "range_requests":reader.range_requests,"whole_archive_downloaded":False,
   "terms_url":R_UDA_URL,"acceptance_path":str(TRAIN/"reports"/"digiface_ruda_acceptance.json"),
   "limitations":["Same synthetic source/generator, but new source identities and image bytes.",
    "No captured videos or timestamps: 3-image groups proxy vector consistency, not temporal capture.",
    "Not real-person, liveness, camera, or workplace evidence."]}
  (STAGE/"identity_split_lock.json").write_text(json.dumps(lock,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
  if TARGET.exists(): raise FileExistsError(f"Refuse overwrite: {TARGET}")
  STAGE.rename(TARGET)
  print(json.dumps({"state":"FRESH_IDENTITY_DATA_READY","path":str(TARGET),"ids":COUNT,
   "images":len(rows),"prior_ids_excluded":len(used),"payload_bytes":payload_bytes,
   "range_bytes_received":reader.bytes_received,"raw_manifest_sha256":lock["raw_manifest_sha256"],
   "roles":{"validation_known":len(val_known),"validation_unknown":len(val_unknown),
   "test_known":len(test_known),"test_unknown":len(test_unknown)}},ensure_ascii=False,indent=2))
 finally: reader.close()

if __name__=="__main__": main()
