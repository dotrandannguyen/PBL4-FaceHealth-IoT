from __future__ import annotations
import hashlib,json,random,shutil,sys,zipfile,io
from datetime import datetime,timezone
from pathlib import Path
from PIL import Image
TRAIN=Path(r"C:\PBL4_ArcFace_Training");BASE=TRAIN/"dataset"/"digiface"
PARTIAL=BASE/".attendance_threshold_20261216_run01_raw.staging"/"raw"
TARGET=BASE/"attendance_threshold_20261216_run01_raw"
STAGE=BASE/".attendance_threshold_20261216_run01_raw.complete-staging"
COUNT=960;FINAL_UNKNOWN=300;IMAGES_PER_ID=8;SEED=20261216;MAX_RANGE=2*1024**3
sys.path.insert(0,str(TRAIN))
from src.data.digiface import HttpRangeReader,DIGIFACE_PART_P1_72_URL,_index_archive,_safe_member_name,R_UDA_URL,MAX_IMAGE_BYTES
def hash_bytes(b):return hashlib.sha256(b).hexdigest()
def hash_file(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def readj(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def prior():
 used=set();hashes=set();sources=[]
 for p in BASE.rglob("identity_map.json"):
  try:d=readj(p)
  except Exception:continue
  ids={int(v["source_identity_number"]) for v in d.values() if isinstance(v,dict) and v.get("source_identity_number") is not None}
  if ids:used|=ids;sources.append({"path":str(p),"ids":len(ids)})
 for p in BASE.rglob("*.jsonl"):
  if p.name not in {"raw_manifest.jsonl","test_manifest.jsonl","train_manifest.jsonl","validation_manifest.jsonl"}:continue
  try:
   for line in p.read_text(encoding="utf-8-sig").splitlines():
    if not line.strip():continue
    r=json.loads(line)
    if r.get("source_identity_number") is not None:used.add(int(r["source_identity_number"]))
    if r.get("sha256"):hashes.add(r["sha256"])
    if r.get("source_sha256"):hashes.add(r["source_sha256"])
  except Exception:continue
 return used,hashes,sources
def main():
 terms=readj(TRAIN/"reports"/"digiface_ruda_acceptance.json")
 if terms.get("agreement_name")!="Microsoft Research Use of Data Agreement v1.0" or "non-commercial" not in terms.get("scope","").lower():
  raise PermissionError("Recorded DigiFace R-UDA acceptance is missing.")
 if TARGET.exists() or STAGE.exists():raise FileExistsError("Final target/staging exists; preserving.")
 if not PARTIAL.is_dir():raise FileNotFoundError("Preserved partial sample folder missing.")
 used,old_hashes,map_sources=prior()
 if len(used)<200:raise RuntimeError(f"Only {len(used)} prior IDs found; refuse leakage-unsafe sample.")
 free=shutil.disk_usage(BASE).free
 if free<6*1024**3:raise OSError(f"Insufficient free space: {free}")
 reader=HttpRangeReader(DIGIFACE_PART_P1_72_URL,max_range_bytes=MAX_RANGE)
 try:
  with zipfile.ZipFile(reader,"r") as zf:
   files=_index_archive(zf)
   available=sorted(i for i,e in files.items() if 0<=i<=1999 and len(e)>=16)
   eligible=[i for i in available if i not in used]
   if len(eligible)<COUNT:raise RuntimeError("Not enough previously unused IDs.")
   full=sorted(random.Random(SEED).sample(eligible,COUNT))
   perm=random.Random(SEED+1).sample(full,len(full))
   vk=set(perm[:80]);vu_all=set(perm[80:480]);tk=set(perm[480:560]);tu_all=set(perm[560:960])
   partial_folders=sorted(p for p in PARTIAL.glob("fresh_*") if p.is_dir())
   partial_ids=set()
   for p in partial_folders:
    try:n=int(p.name.rsplit("_",1)[1]);partial_ids.add(full[n-1])
    except Exception:continue
   vu_partial=vu_all&partial_ids;tu_partial=tu_all&partial_ids
   if len(vu_partial)>FINAL_UNKNOWN or len(tu_partial)>FINAL_UNKNOWN:raise RuntimeError("Partial roles exceed target quotas.")
   vu=vu_partial|set(random.Random(SEED+2).sample(sorted(vu_all-vu_partial),FINAL_UNKNOWN-len(vu_partial)))
   tu=tu_partial|set(random.Random(SEED+3).sample(sorted(tu_all-tu_partial),FINAL_UNKNOWN-len(tu_partial)))
   chosen_ids=sorted(vk|vu|tk|tu)
   if len(chosen_ids)!=760 or (vk&vu) or (tk&tu) or len((vk|vu)&(tk|tu)):raise AssertionError("Invalid identity split.")
   role={}
   for s,r in [(vk,"known"),(vu,"unknown"),(tk,"known"),(tu,"unknown")]:
    for i in s:role[i]=( "validation" if s is vk or s is vu else "test",r)
   if STAGE.exists():raise FileExistsError(STAGE)
   raw=STAGE/"raw";raw.mkdir(parents=True)
   rows=[];idmap={};seen_hash=set();payload_bytes=0
   index_by_source={source:i+1 for i,source in enumerate(full)}
   for n,source_id in enumerate(chosen_ids,1):
    full_index=index_by_source[source_id];pseudo=f"fresh_{full_index:04d}"
    split,kind=role[source_id]
    entries=sorted(files[source_id],key=lambda x:_safe_member_name(x.filename)[2])
    selected16=sorted(random.Random(SEED^(source_id*1000003)).sample(entries,16),
                      key=lambda x:_safe_member_name(x.filename)[2])
    idmap[pseudo]={"source_identity_number":source_id,"split":split,"role":kind}
    partial_dir=PARTIAL/pseudo
    if partial_dir.is_dir():
     file_map=sorted(partial_dir.glob("*.png"))
     if len(file_map)<8:raise RuntimeError(f"Partial identity lacks 8 images: {pseudo}")
     picked=file_map[:8]
     for j,source in enumerate(picked):
      payload=source.read_bytes()
      parsed=_safe_member_name(selected16[j].filename)
      if parsed is None or parsed[1]!=source_id:raise AssertionError("Partial/source mapping mismatch")
      source_rel=selected16[j].filename;source_index=parsed[2]
      with Image.open(io.BytesIO(payload)) as im:
       im.verify()
      with Image.open(io.BytesIO(payload)) as im:im.load();w,h=im.size
      digest=hash_bytes(payload)
      if digest in old_hashes:raise ValueError("Raw image hash overlaps previous manifest.")
      dest_name=f"img_{j+1:02d}.png"
      rel=f"{pseudo}/{dest_name}"
      out=raw/rel;out.parent.mkdir(parents=True,exist_ok=True)
      with out.open("xb") as f:f.write(payload)
      if digest in seen_hash:raise ValueError("Within-run image byte duplicate.")
      seen_hash.add(digest);payload_bytes+=len(payload)
      rows.append({"identity":pseudo,"path":rel,"source_rel":source_rel,"source_identity_number":source_id,
       "source_image_index":source_index,"split":split,"role":kind,"sha256":digest,"width":w,"height":h})
    else:
     # 8-image protocol subset is sampled from each source identity's deterministic 16-image pool.
     for j,info in enumerate(selected16[:8],1):
      parsed=_safe_member_name(info.filename)
      if parsed is None or parsed[1]!=source_id:raise AssertionError("Archive identity mismatch")
      with zf.open(info,"r") as stream:payload=stream.read(MAX_IMAGE_BYTES+1)
      if len(payload)!=info.file_size or len(payload)>MAX_IMAGE_BYTES:raise ValueError(f"Bad archive member: {info.filename}")
      with Image.open(io.BytesIO(payload)) as im:im.verify()
      with Image.open(io.BytesIO(payload)) as im:im.load();w,h=im.size
      digest=hash_bytes(payload)
      if digest in old_hashes or digest in seen_hash:raise ValueError(f"Image hash overlap: {info.filename}")
      seen_hash.add(digest);payload_bytes+=len(payload)
      rel=f"{pseudo}/img_{j:02d}.png";out=raw/rel;out.parent.mkdir(parents=True,exist_ok=True)
      with out.open("xb") as f:f.write(payload)
      rows.append({"identity":pseudo,"path":rel,"source_rel":info.filename,"source_identity_number":source_id,
       "source_image_index":parsed[2],"split":split,"role":kind,"sha256":digest,"width":w,"height":h})
    if n%100==0:print(f"Prepared final sample {n}/{len(chosen_ids)} identities",flush=True)
  manifest=STAGE/"raw_manifest.jsonl"
  with manifest.open("x",encoding="utf-8") as f:
   for r in sorted(rows,key=lambda x:(x["identity"],x["path"])):f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n")
  (STAGE/"identity_map.json").write_text(json.dumps(idmap,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
  def shaf(p):return hash_file(p)
  lock={"state":"IDENTITY_SPLIT_LOCKED_BEFORE_ALIGNMENT_AND_MODEL_INFERENCE","created_at_utc":datetime.now(timezone.utc).isoformat(),
   "seed":SEED,"images_per_identity":IMAGES_PER_ID,"selected_identity_count":len(chosen_ids),
   "validation_known_identities":len(vk),"validation_unknown_identities":len(vu),
   "test_known_identities":len(tk),"test_unknown_identities":len(tu),
   "prior_source_identity_count":len(used),"prior_identity_maps":map_sources,
   "identity_overlap_with_prior_maps":0,"source_ids":chosen_ids,
   "validation_known_source_ids":sorted(vk),"validation_unknown_source_ids":sorted(vu),
   "test_known_source_ids":sorted(tk),"test_unknown_source_ids":sorted(tu),
   "reused_unscored_partial_identity_count":len(partial_ids&set(chosen_ids)),
   "raw_image_count":len(rows),"raw_payload_bytes":payload_bytes,"raw_manifest_sha256":shaf(manifest),
   "source":"Microsoft DigiFace-1M official P1 synthetic shard","source_url":DIGIFACE_PART_P1_72_URL,
   "etag":reader.etag,"archive_bytes":reader.size,"range_bytes_received":reader.bytes_received,
   "range_requests":reader.range_requests,"whole_archive_downloaded":False,
   "terms_url":R_UDA_URL,"acceptance_path":str(TRAIN/"reports"/"digiface_ruda_acceptance.json"),
   "limitations":["Same DigiFace synthetic source/generator, but all evaluated source IDs are unseen in prior manifests.",
    "No capture video/timestamps; 3-image groups reproduce the vector gate but cannot validate time-spaced live frames.",
    "Not evidence of real-person, liveness, webcam, or workforce performance."]}
  (STAGE/"identity_split_lock.json").write_text(json.dumps(lock,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
  if TARGET.exists():raise FileExistsError(TARGET)
  STAGE.rename(TARGET)
  print(json.dumps({"state":"FRESH_IDENTITY_SAMPLE_LOCKED","path":str(TARGET),"ids":len(chosen_ids),
   "images":len(rows),"prior_ids_excluded":len(used),"previously_unscored_partial_ids_reused":lock["reused_unscored_partial_identity_count"],
   "payload_bytes":payload_bytes,"range_bytes_received":reader.bytes_received,"manifest_sha256":lock["raw_manifest_sha256"],
   "roles":{"validation_known":len(vk),"validation_unknown":len(vu),"test_known":len(tk),"test_unknown":len(tu)}},ensure_ascii=False,indent=2))
 finally:reader.close()
if __name__=="__main__":main()
