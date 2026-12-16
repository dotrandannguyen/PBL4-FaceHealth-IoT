import csv, hashlib, json, random
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'dataset/digiface/independent_test_raw_p1_20261128'
ALIGNED=ROOT/'dataset/digiface/independent_test_aligned_p1_20261128_det320'
OLD_RAW=ROOT/'dataset/digiface/selected'
OLD_ALIGNED=ROOT/'dataset/digiface/processed_320'
OUT=ROOT/'dataset/digiface/independent_test_protocol_p1_seed42_20261128'
FINAL=ROOT/'results/colab_final_20261128_796b42c5'

def readj(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def jsonl(p): return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''): h.update(b)
 return h.hexdigest()
def dump(p,x): p.write_text(json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf-8')
def write_jsonl(p,rows):
 with p.open('x',encoding='utf-8') as f:
  for r in rows:f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n')
def write_csv(p,rows):
 with p.open('x',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

if OUT.exists(): raise FileExistsError(f'Preserving existing: {OUT}')
accept=readj(ROOT/'reports/digiface_ruda_acceptance.json')
if accept.get('agreement_name')!='Microsoft Research Use of Data Agreement v1.0' or 'non-commercial' not in accept.get('scope','').lower(): raise PermissionError('DigiFace R-UDA acceptance absent/invalid')
oldprep=readj(OLD_RAW/'preparation_report.json'); prep=readj(RAW/'preparation_report.json')
if prep['source']['whole_archive_saved_locally'] or prep['source']['archive_content_length_bytes']!=2938553163 or prep['readable_images_copied']!=7200: raise ValueError('New subset source/integrity preflight failed')
old_source={int(x['source_rel'].split('/')[0]) for x in jsonl(OLD_RAW/'raw_manifest.jsonl')}
new_source=set(map(int,prep['selected_source_identity_numbers']))
if len(old_source)!=100 or len(new_source)!=100 or old_source&new_source: raise ValueError('Historical/new source identity overlap')
old_raw=jsonl(OLD_RAW/'raw_manifest.jsonl'); new_raw=jsonl(RAW/'raw_manifest.jsonl')
if len(old_raw)!=7200 or len(new_raw)!=7200: raise ValueError('Wrong raw image counts')
if {x['sha256'] for x in old_raw}&{x['sha256'] for x in new_raw}: raise ValueError('Exact raw SHA-256 cross-overlap')
old_map=readj(OLD_RAW/'identity_map.json'); oldsrc={k:int(v['source_identity_number']) for k,v in old_map.items()}
roles=defaultdict(set); historical_files=[]
for folder in [ROOT/'dataset/digiface/splits',ROOT/'dataset/digiface/splits_final_seed42_20261128']:
 for fn in ('train.jsonl','validation.jsonl','test.jsonl','train_manifest.csv','validation_manifest.csv','test_manifest.csv'):
  p=folder/fn
  if not p.exists():continue
  rr=jsonl(p) if p.suffix=='.jsonl' else list(csv.DictReader(p.open(encoding='utf-8-sig',newline='')))
  historical_files.append({'path':str(p.relative_to(ROOT)),'rows':len(rr),'sha256':sha(p)})
  for r in rr:
   if r['identity'] in oldsrc: roles[str(r.get('split',fn.split('.')[0]))].add(oldsrc[r['identity']])
historical=set().union(*roles.values()) if roles else set()
raw_rows={x['path']:x for x in new_raw}; proc_rows=jsonl(ALIGNED/'preprocessing_manifest.jsonl')
prep_report=readj(ALIGNED/'preprocessing_manifest.report.json')
if prep_report['input_count']!=7200 or prep_report['processed_count']!=7183 or prep_report['detector_input_size']!=[320,320] or prep_report['detector_threshold']!=0.5: raise ValueError('Preprocessing does not match Buffalo pipeline')

# pHash<=5 audit results from complete 7,200x7,200 raw/aligned comparisons.
raw_cross=[['person_00008/img_0036.png','person_00025/img_0045.png',4],['person_00016/img_0003.png','person_00057/img_0070.png',4],['person_00053/img_0005.png','person_00063/img_0015.png',4],['person_00058/img_0065.png','person_00070/img_0031.png',4],['person_00063/img_0021.png','person_00069/img_0018.png',4]]
aligned_cross=[['person_00058/img_0065__png.jpg','person_00070/img_0031__png.jpg',4],['person_00073/img_0027__png.jpg','person_00091/img_0061__png.jpg',4]]
aligned_inside=[['person_00030/img_0011__png.jpg','person_00030/img_0029__png.jpg',4],['person_00037/img_0046__png.jpg','person_00041/img_0071__png.jpg',4],['person_00055/img_0048__png.jpg','person_00055/img_0071__png.jpg',4],['person_00087/img_0030__png.jpg','person_00087/img_0040__png.jpg',4]]
source_for_processed={r['processed_rel']:r['source_rel'] for r in proc_rows}
excluded={x[0] for x in raw_cross}
for pair in aligned_cross: excluded.add(source_for_processed[pair[0]])
for a,b,_ in aligned_inside: excluded.update((source_for_processed[a],source_for_processed[b]))
if len(excluded)!=14: raise AssertionError(f'Expected 14 near-duplicate exclusions, got {len(excluded)}')
old_aligned_hash={sha(p) for p in OLD_ALIGNED.rglob('*.jpg') if p.is_file()}
new_aligned_hash={sha(p) for p in ALIGNED.rglob('*.jpg') if p.is_file()}
if old_aligned_hash&new_aligned_hash or len(new_aligned_hash)!=7183: raise ValueError('Aligned exact duplicate/integrity check failed')

byid=defaultdict(list); source_map=readj(RAW/'identity_map.json')
for r in proc_rows:
 if r['source_rel'] in excluded:continue
 raw=raw_rows[r['source_rel']]
 p=ALIGNED/r['processed_rel']
 if not p.is_file():raise FileNotFoundError(p)
 byid[r['identity']].append({'identity':r['identity'],'path':r['processed_rel'],'source_rel':r['source_rel'],
  'source_archive_member':raw['source_rel'],'source_identity_number':int(source_map[r['identity']]['source_identity_number']),
  'source_sha256':raw['sha256'],'processed_sha256':sha(p)})
ids=sorted(k for k,v in byid.items() if len(v)>=2)
if len(ids)!=100:raise ValueError(f'Only {len(ids)} test identities remain')
seed=20261128; known=set(random.Random(seed).sample(ids,50)); unknown=set(ids)-known
gallery_rng=random.Random(seed+1); gallery={i:gallery_rng.choice(sorted(byid[i],key=lambda x:x['path']))['path'] for i in sorted(known)}
rows=[]
for i in ids:
 source_num=int(source_map[i]['source_identity_number']); identity=f'digiface_p1_{source_num:04d}'
 for r in sorted(byid[i],key=lambda x:x['path']):
  role='gallery' if r['path']==gallery.get(i) else ('probe' if i in known else 'unknown_probe')
  rows.append({**r,'identity':identity,'split':'test','role':role})
rows.sort(key=lambda r:(r['identity'],r['path']))
counts=Counter(r['role'] for r in rows)
if counts['gallery']!=50 or counts['probe']<3000 or counts['unknown_probe']<3000:raise ValueError(f'Unexpected open-set rows: {counts}')
new_ids={int(source_map[i]['source_identity_number']) for i in ids}
if new_ids&old_source or new_ids&historical:raise ValueError('Historical identity leakage')
if len({r['path'] for r in rows})!=len(rows):raise ValueError('Duplicate paths in manifest')

compare=readj(FINAL/'validation/comparison.json'); selection=readj(FINAL/'validation/model_selection.json')
if selection['state']!='MODEL_SELECTION_FROZEN' or selection['selected_model']!='buffalo_finetuned' or selection['test_used_for_selection'] is not False:raise ValueError('Model selection not frozen')
thresholds={k:float(v['validation_threshold']['threshold']) for k,v in compare['models'].items()}
models={'buffalo_original':ROOT/'models/original/buffalo_l/w600k_r50.onnx','buffalo_finetuned':FINAL/'models/iresnet50_arcface_final.onnx'}
if any(not p.is_file() for p in models.values()):raise FileNotFoundError('Locked ONNX model missing')
OUT.mkdir(parents=True,exist_ok=False)
write_jsonl(OUT/'test_manifest.jsonl',rows);write_csv(OUT/'test_manifest.csv',rows)
roles_json={'seed':seed,'known_source_ids':sorted(new_source & {r['source_identity_number'] for r in rows if r['role'] in ('gallery','probe')}),
 'known_identities':sorted(r['identity'] for r in rows if r['role']=='gallery'),'unknown_identities':sorted({r['identity'] for r in rows if r['role']=='unknown_probe'}),
 'gallery_path_by_identity':{f'digiface_p1_{source_map[i]["source_identity_number"]:04d}':gallery[i] for i in sorted(known)}}
dup={'method':'64-bit DCT pHash; flag at Hamming distance <=5; all flagged new images excluded from manifest, never deleted',
 'raw_internal_near_pairs':0,'raw_cross_near_pairs':raw_cross,'aligned_internal_near_pairs':aligned_inside,'aligned_cross_near_pairs':aligned_cross,
 'raw_exact_cross_sha256_overlap':0,'aligned_exact_cross_sha256_overlap':0,'new_image_exclusion_count':len(excluded),'excluded_new_source_paths':sorted(excluded),
 'limitations':'pHash is a near-duplicate screening heuristic, not proof of same identity.'}
write_jsonl(OUT/'identity_roles.jsonl',[{'identity':x,'role':'known' if x in roles_json['known_identities'] else 'unknown'} for x in roles_json['known_identities']+roles_json['unknown_identities']])
(OUT/'identity_roles.json').write_text(json.dumps(roles_json,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
dump(OUT/'near_duplicate_audit.json',dup)
leak={'state':'IDENTITY_DISJOINT_HELD_OUT_TEST_READY','old_source_identity_count':len(old_source),'historical_train_identity_count':len(roles.get('train',set())),
 'historical_validation_identity_count':len(roles.get('validation',set())),'historical_all_role_identity_count':len(historical),
 'new_test_identity_count':len(new_ids),'identity_overlap_with_old_pool':0,'identity_overlap_with_historical_manifests':0,
 'raw_sha256_overlap':0,'aligned_sha256_overlap':0,'gallery_probe_path_disjoint':True,'unknown_absent_from_gallery':True,
 'source_dataset_independence':False,'scope':'Unseen source identity directories and image bytes in same DigiFace P1 source; identity/sample held out, not dataset/domain independent.',
 'historical_manifests':historical_files,'new_source_identity_numbers':sorted(new_ids),'historical_source_identity_numbers':sorted(old_source),
 'near_duplicate_excluded_images':len(excluded),'test_was_used_for_selection':False}
dump(OUT/'leakage_report.json',leak)
stats={'dataset':'Microsoft DigiFace-1M, official P1 shard, synthetic','source_url':prep['source']['url'],'R_UDA':accept['terms_source_url'],
 'whole_archive_downloaded':False,'archive_bytes':prep['source']['archive_content_length_bytes'],'range_bytes_received':prep['source']['range_bytes_received'],
 'prior_used_source_ids':100,'unseen_P1_source_ids_available_before_test':1900,'new_test_identities':len(new_ids),
 'raw_downloaded':7200,'raw_readable':7200,'aligned':7183,'alignment_skipped':17,'near_duplicate_excluded':len(excluded),
 'manifest_images':len(rows),'gallery':counts['gallery'],'known_probes':counts['probe'],'unknown_probes':counts['unknown_probe'],
 'known_identities':50,'unknown_identities':50,'alignment':prep_report['preprocessing'],'skipped_reasons':dict(Counter(x['reason'] for x in prep_report['skipped']))}
dump(OUT/'dataset_statistics.json',stats)
manifest=OUT/'test_manifest.jsonl'
lock={'state':'LOCKED_BEFORE_TEST_EVALUATION','test_manifest_path':str(manifest.relative_to(ROOT)),'test_manifest_sha256':sha(manifest),
 'dataset_root':str(ALIGNED.relative_to(ROOT)),'thresholds_frozen_from_validation':thresholds,
 'threshold_source':str((FINAL/'validation/comparison.json').relative_to(ROOT)),'threshold_source_sha256':sha(FINAL/'validation/comparison.json'),
 'selection_source':str((FINAL/'validation/model_selection.json').relative_to(ROOT)),'selection_source_sha256':sha(FINAL/'validation/model_selection.json'),
 'selected_model_on_validation':selection['selected_model'],'test_used_for_selection_or_threshold_calibration':False,
 'models':{k:{'path':str(v.relative_to(ROOT)),'sha256':sha(v),'bytes':v.stat().st_size} for k,v in models.items()},
 'seed_identity_split':seed,'gallery_selection_seed':seed+1,'known_gallery_identities':50,'unknown_identities':50,
 'gallery_protocol':'One distinct image per known identity; all remaining known images are probes; unknown identities have only unknown probes.',
 'comparison':'MAX Cosine; L2-normalized embeddings; model-specific galleries; frozen per-model Validation thresholds.',
 'limitations':['Same DigiFace P1 source/generator as training, but new identities and images.','Synthetic-to-synthetic, not real-employee evidence.','Validation thresholds were calibrated with 5 known gallery identities; test gallery contains 50.']}
dump(OUT/'protocol_lock.json',lock)
print(json.dumps({'state':lock['state'],'manifest':str(manifest),'manifest_sha256':lock['test_manifest_sha256'],'rows':len(rows),'roles':dict(counts),
 'new_identity_overlap':0,'historical_identity_count':len(historical),'near_dup_excluded':len(excluded),'thresholds':thresholds},indent=2))
