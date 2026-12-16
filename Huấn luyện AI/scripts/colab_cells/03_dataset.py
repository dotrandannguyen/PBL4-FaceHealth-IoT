# Cell 3 — Verify user-provided R-UDA record, all crops, labels, split isolation and input normalization.
from collections import Counter
from PIL import Image
from src.utils.io import read_jsonl, sha256_file
from src.data.dataset import IdentityImageDataset
from scripts.verify_colab_bundles import verify_extracted_project

EXTRACTED_AUDIT=verify_extracted_project(PROJECT_ROOT)
acceptance=json.loads((PROJECT_ROOT/'reports/digiface_ruda_acceptance.json').read_text(encoding='utf-8'))
terms=str(acceptance.get('terms_source_url','')).lower(); confirmation=str(acceptance.get('confirmation_text','')).lower()
if 'user-provided' not in str(acceptance.get('record_type','')).lower(): raise PermissionError('No team-provided R-UDA acceptance record.')
if 'github.com/microsoft/digiface1m' not in terms or not (('academic' in confirmation or 'học thuật' in confirmation) and ('non-commercial' in confirmation or 'phi thương mại' in confirmation)):
    raise PermissionError('R-UDA record does not match Microsoft academic non-commercial use.')
DATA_ROOT=PROJECT_ROOT/'dataset/digiface/processed_320'; SPLIT_ROOT=PROJECT_ROOT/'dataset/digiface/splits'
processed=read_jsonl(DATA_ROOT/'manifest.jsonl')
splits={name:read_jsonl(SPLIT_ROOT/f'{name}.jsonl') for name in ('train','validation','test')}
all_ids={str(row['identity']) for row in processed}
if len(processed)!=7182 or len(all_ids)!=100: raise ValueError(f'Expected 7,182 crops/100 IDs; found {len(processed)}/{len(all_ids)}')
if {n:len(v) for n,v in splits.items()}!={'train':4309,'validation':60,'test':60}: raise ValueError(f'Unexpected split counts: { {n:len(v) for n,v in splits.items()} }')
by_path={str(r['processed_rel']).replace('\\','/'):r for r in processed}
identity_sets={n:{str(r['identity']) for r in rows} for n,rows in splits.items()}
path_sets={n:{str(r['path']).replace('\\','/') for r in rows} for n,rows in splits.items()}
hash_sets={n:{str(r.get('processed_sha256') or r.get('sha256')) for r in rows} for n,rows in splits.items()}
for a,b in (('train','validation'),('train','test'),('validation','test')):
    if identity_sets[a]&identity_sets[b] or path_sets[a]&path_sets[b] or hash_sets[a]&hash_sets[b]: raise ValueError(f'Identity/path/hash leakage: {a} vs {b}')
valid_images=0
for row in processed:
    rel=str(row['processed_rel']).replace('\\','/'); pure=safe_member(rel); image=DATA_ROOT.joinpath(*pure.parts).resolve()
    if DATA_ROOT.resolve() not in image.parents or not image.is_file(): raise FileNotFoundError(f'Missing/unsafe crop: {rel}')
    if row.get('processed_sha256') and sha256_file(image).lower()!=row['processed_sha256'].lower(): raise ValueError(f'Crop SHA mismatch: {rel}')
    with Image.open(image) as im: im.verify()
    with Image.open(image) as im:
        im.load()
        if im.size!=(112,112) or im.mode!='RGB': raise ValueError(f'Expected 112x112 RGB crop: {rel}, got {im.mode}/{im.size}')
    valid_images+=1
for name,rows in splits.items():
    for row in rows:
        rel=str(row['path']).replace('\\','/'); source=by_path.get(rel)
        if source is None or str(source['identity'])!=str(row['identity']): raise ValueError(f'Label/path mismatch: {rel}')
        if row.get('processed_sha256') and source.get('processed_sha256') and row['processed_sha256']!=source['processed_sha256']: raise ValueError(f'Split hash mismatch: {rel}')
labels=json.loads((SPLIT_ROOT/'labels.json').read_text(encoding='utf-8'))
if len(labels)!=60 or set(labels)!=identity_sets['train'] or sorted(labels.values())!=list(range(60)): raise ValueError('Train label map is not exact contiguous 0..59.')
summary=json.loads((SPLIT_ROOT/'split_summary.json').read_text(encoding='utf-8'))
if any(summary.get(k) is not False for k in ('identity_overlap','image_path_overlap','exact_hash_overlap')): raise ValueError('Split summary does not assert isolation.')
role_counts={n:Counter(r.get('role') for r in rows) for n,rows in splits.items()}
for name in ('validation','test'):
    rows=splits[name]
    if not role_counts[name].get('gallery') or not role_counts[name].get('probe') or not role_counts[name].get('unknown_probe'): raise ValueError(f'{name} gallery/probe roles incomplete.')
    gallery_ids={str(r['identity']) for r in rows if r.get('role')=='gallery'}
    known_ids={str(r['identity']) for r in rows if r.get('role')=='probe'}
    unknown_ids={str(r['identity']) for r in rows if r.get('role')=='unknown_probe'}
    gallery_paths={str(r['path']) for r in rows if r.get('role')=='gallery'}
    probe_paths={str(r['path']) for r in rows if r.get('role') in {'probe','unknown_probe'}}
    if not known_ids<=gallery_ids or unknown_ids&gallery_ids or gallery_paths&probe_paths: raise ValueError(f'{name} gallery/probe identity or image overlap.')
train_ds=IdentityImageDataset(SPLIT_ROOT/'train.jsonl',DATA_ROOT,labels,augment={})
sample,label=train_ds[0]
if tuple(sample.shape)!=(3,112,112) or sample.dtype!=torch.float32 or not torch.isfinite(sample).all(): raise ValueError('Model input must be finite float32 CHW RGB 112x112.')
if float(sample.min()) < -1.001 or float(sample.max()) > 1.001: raise ValueError('Input normalization is not [-1,1].')
DATA_AUDIT={'state':'DATASET_VERIFIED','aligned_images':valid_images,'identities':len(all_ids),'train_images':len(splits['train']),
 'train_identities':len(identity_sets['train']),'validation_rows':len(splits['validation']),'validation_identities':len(identity_sets['validation']),
 'test_rows':len(splits['test']),'test_identities':len(identity_sets['test']),'identity_path_hash_disjoint':True,
 'gallery_probe_roles_verified':True,'processed_images_sha_decode_passed':True,
 'input_contract':'RGB 112x112, float32 NCHW, (pixel-127.5)/127.5 => [-1,1]',
 'test_protocol':'previously viewed exploratory set; no test inference before selection lock',
 'session_metadata_available':False,'extracted_bundle_audit':EXTRACTED_AUDIT,'roles':{n:dict(c) for n,c in role_counts.items()}}
DATA_AUDIT_PATH=PROJECT_ROOT/'results/metrics'/f'colab_dataset_audit_{RUN_ID}.json'
if DATA_AUDIT_PATH.exists(): raise FileExistsError(f'Preserving prior dataset audit: {DATA_AUDIT_PATH}')
DATA_AUDIT_PATH.parent.mkdir(parents=True,exist_ok=True); DATA_AUDIT_PATH.write_text(json.dumps(DATA_AUDIT,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(DATA_AUDIT,ensure_ascii=False,indent=2)); write_state(dataset_audit_path=str(DATA_AUDIT_PATH))
