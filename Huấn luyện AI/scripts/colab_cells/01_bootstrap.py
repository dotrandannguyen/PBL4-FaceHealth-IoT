# Cell 1 — Bootstrap: consent gate, checksums, safe extraction and stable RUN_ID.
from pathlib import Path, PurePosixPath
import hashlib, json, os, platform, re, shutil, stat, subprocess, sys, time, uuid, zipfile

CONTENT_ROOT=Path(os.environ.get('PBL4_COLAB_CONTENT_ROOT','/content')).resolve()
CONTENT_ROOT.mkdir(parents=True,exist_ok=True)
APPROVAL_PHRASE='I_CONFIRM_CLOUD_PROCESSING_IS_APPROVED_UNDER_R_UDA'
EXPECTED_DATASET_ZIP_SHA256='620a4ca4e15966457269df15408708443046c305894b2c658f33d8ff74d0b6a8'
CODE_MANIFEST='CODE_BUNDLE_MANIFEST.json'; DATA_MANIFEST='DIGIFACE_DATA_BUNDLE_MANIFEST.json'
RUN_ID=time.strftime('%Y%m%d_%H%M%S',time.gmtime())+'_'+uuid.uuid4().hex[:8]
RESUME_LATEST=None; RESUME_BEST=None; RESUME_METADATA=None; RESUME_DIR=None
response=input('Chỉ sau khi nhóm/trường đã cho phép xử lý cloud theo R-UDA, nhập '+APPROVAL_PHRASE+': ').strip()
if response!=APPROVAL_PHRASE: raise PermissionError('R-UDA/cloud gate chưa được xác nhận; dữ liệu chưa được mở hoặc giải nén.')
CLOUD_PROCESSING_APPROVED=True

def safe_member(name):
    if not isinstance(name,str) or not name or '\\' in name or '\x00' in name or any(ord(c)<32 for c in name): raise ValueError(f'ZIP path không an toàn: {name!r}')
    parts=name.split('/')
    if name.startswith('/') or any(part in {'','.','..'} for part in parts): raise ValueError(f'ZIP path traversal/absolute bị từ chối: {name!r}')
    if ':' in parts[0] or parts[0].startswith('~'): raise ValueError(f'ZIP path ngoài root bị từ chối: {name!r}')
    for part in parts:
        if part.endswith(('.',' ')) or re.search(r'[<>:"|?*]',part): raise ValueError(f'Tên ZIP không an toàn: {name!r}')
        if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',part): raise ValueError(f'Tên thiết bị Windows bị từ chối: {name!r}')
    return PurePosixPath(*parts)

def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def inspect_zip(path,kind):
    manifest_name=CODE_MANIFEST if kind=='code' else DATA_MANIFEST
    with zipfile.ZipFile(path,'r') as z:
        files={}; folded=set(); total=0
        for info in z.infolist():
            name=info.filename[:-1] if info.is_dir() and info.filename.endswith('/') else info.filename
            safe_member(name); mode=(info.external_attr>>16)&0o170000
            if mode==stat.S_IFLNK or info.flag_bits&1: raise ValueError(f'ZIP symlink/encryption: {name}')
            if info.is_dir(): continue
            if name.casefold() in folded: raise ValueError(f'ZIP duplicate/case collision: {name}')
            folded.add(name.casefold()); files[name]=info; total+=info.file_size
        if total>5*1024**3: raise ValueError(f'Expanded archive exceeds 5 GiB: {path}')
        bad=z.testzip()
        if bad: raise ValueError(f'ZIP CRC failed at {bad}')
        if manifest_name not in files: raise ValueError(f'{path.name} lacks {manifest_name}')
        manifest=json.loads(z.read(manifest_name).decode('utf-8'))
        expected='code' if kind=='code' else 'digiface_aligned_dataset'
        if manifest.get('bundle_type')!=expected: raise ValueError(f'Unexpected bundle type: {manifest.get("bundle_type")}')
        rows=manifest.get('files'); declared={}
        if not isinstance(rows,list) or not rows: raise ValueError(f'Empty/malformed manifest: {path}')
        for row in rows:
            rel=str(row.get('path','')); safe_member(rel); digest=str(row.get('sha256',''))
            parts={x.lower() for x in PurePosixPath(rel).parts}
            if rel in declared or not re.fullmatch(r'[0-9a-fA-F]{64}',digest) or int(row.get('bytes',-1))<0: raise ValueError(f'Invalid/duplicate manifest row: {rel}')
            if rel.lower().endswith('.env') or PurePosixPath(rel).suffix.lower() in {'.sql','.db','.sqlite','.sqlite3','.mdf','.ldf'} or parts&{'checkpoints','raw','employee_data','mariadb'}: raise ValueError(f'Forbidden data in bundle: {rel}')
            declared[rel]=row
        if set(files)!=set(declared)|{manifest_name}: raise ValueError(f'ZIP entries differ from manifest: {path}')
        for rel,row in declared.items():
            if files[rel].file_size!=int(row['bytes']): raise ValueError(f'ZIP length differs from manifest: {rel}')
            h=hashlib.sha256()
            with z.open(files[rel],'r') as stream:
                for block in iter(lambda:stream.read(1024*1024),b''): h.update(block)
            if h.hexdigest().lower()!=row['sha256'].lower(): raise ValueError(f'ZIP member SHA mismatch: {rel}')
    return {'path':Path(path).resolve(),'kind':kind,'manifest_name':manifest_name,'manifest':manifest,
            'members':files,'declared':declared,'expanded':total,'archive_sha256':file_hash(path)}

def verify_extracted(root):
    root=Path(root).resolve(); acceptance=set()
    required={'code':{'notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb','scripts/verify_weights.py','models/original/buffalo_l/w600k_r50.onnx'},
      'digiface_aligned_dataset':{'dataset/digiface/processed_320/manifest.jsonl','dataset/digiface/splits/train.jsonl','dataset/digiface/splits/validation.jsonl','dataset/digiface/splits/test.jsonl'}}
    records=[]
    for filename,kind in ((CODE_MANIFEST,'code'),(DATA_MANIFEST,'digiface_aligned_dataset')):
        path=root/filename
        if not path.is_file(): raise FileNotFoundError(path)
        manifest=json.loads(path.read_text(encoding='utf-8'))
        if manifest.get('bundle_type')!=kind or not isinstance(manifest.get('files'),list): raise ValueError(f'Invalid extracted manifest: {path}')
        seen=set()
        for row in manifest['files']:
            rel=str(row['path']); pure=safe_member(rel)
            if rel in seen: raise ValueError(f'Duplicate manifest path: {rel}')
            seen.add(rel); target=root.joinpath(*pure.parts)
            if target.is_symlink() or root not in target.resolve().parents or not target.is_file(): raise FileNotFoundError(f'Missing/outside extracted file: {rel}')
            if target.stat().st_size!=int(row['bytes']) or file_hash(target).lower()!=row['sha256'].lower(): raise ValueError(f'Extracted file SHA/size mismatch: {rel}')
            if rel=='reports/digiface_ruda_acceptance.json': acceptance.add(file_hash(target))
        if required[kind]-seen: raise ValueError(f'Extracted project missing {sorted(required[kind]-seen)}')
        records.append({'bundle_type':kind,'file_count':len(seen)})
    if len(acceptance)!=1: raise ValueError('Code/data R-UDA acceptance records differ or missing')
    return records

def discover():
    found={'code':[],'digiface_aligned_dataset':[]}; invalid=[]
    for p in sorted(CONTENT_ROOT.glob('*.zip')):
        try:
            with zipfile.ZipFile(p,'r') as z: names=set(z.namelist())
            kinds=[k for k,m in (('code',CODE_MANIFEST),('digiface_aligned_dataset',DATA_MANIFEST)) if m in names]
            if len(kinds)>1: raise ValueError('one ZIP cannot be both code and dataset')
            if kinds: found[kinds[0]].append(inspect_zip(p,kinds[0]))
        except (OSError,ValueError,zipfile.BadZipFile,json.JSONDecodeError) as exc: invalid.append(f'{p.name}: {type(exc).__name__}: {exc}')
    for kind,items in found.items():
        if len(items)>1: raise ValueError(f'Multiple {kind} ZIPs staged; keep exactly one.')
    return found,invalid

CANONICAL_ROOT=CONTENT_ROOT/'PBL4_ArcFace_Training'
PROJECT_ROOT=None
if CANONICAL_ROOT.exists():
    try:
        verify_extracted(CANONICAL_ROOT); PROJECT_ROOT=CANONICAL_ROOT
        print('Reusing verified project root; no overwrite:',PROJECT_ROOT)
    except Exception as exc: print('Preserving incomplete/old project root:',type(exc).__name__,str(exc))
BUNDLES,INVALID_ZIPS=discover()
if PROJECT_ROOT is None:
    missing=[kind for kind,items in BUNDLES.items() if len(items)!=1]
    if missing:
        detail='\n'.join(INVALID_ZIPS) if INVALID_ZIPS else '(no ZIP with a recognized bundle manifest)'
        raise FileNotFoundError(f'Need pbl4_arcface_code_gpu_autofix_v5.zip and digiface_aligned_dataset_final_review3_20261124.zip (or one ZIP of each manifest type) in /content; missing={missing}. Invalid ZIPs: {detail}. A Colab runtime reset deletes /content; manually stage both exact bundles again in Files panel.')
    CODE_BUNDLE=BUNDLES['code'][0]; DATA_BUNDLE=BUNDLES['digiface_aligned_dataset'][0]
    if DATA_BUNDLE['archive_sha256'].lower()!='620a4ca4e15966457269df15408708443046c305894b2c658f33d8ff74d0b6a8': raise ValueError('Dataset ZIP SHA-256 mismatch: '+DATA_BUNDLE['archive_sha256'])
    req_code={'configs/train_digiface_gpu.yaml','configs/evaluation_digiface.yaml','reports/02_weight_compatibility.json','reports/digiface_ruda_acceptance.json','models/original/buffalo_l/w600k_r50.onnx','notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb','scripts/build_autofix_notebook.py','scripts/simulate_colab_clean_bootstrap.py','scripts/verify_weights.py','scripts/verify_colab_bundles.py','scripts/train.py','scripts/evaluate.py','scripts/export_onnx.py','scripts/freeze_selection.py','scripts/import_gpu_handoff.py','scripts/finalize_gpu_handoff.py','scripts/export_resume_bundle.py','requirements-colab.txt',
      'scripts/colab_cells/01_bootstrap.py','scripts/colab_cells/02_environment.py','scripts/colab_cells/03_dataset.py',
      'scripts/colab_cells/04_verify_weights.py','scripts/colab_cells/05_train.py','scripts/colab_cells/06_validation.py',
      'scripts/colab_cells/07_model_selection.py','scripts/colab_cells/08_export.py','scripts/colab_cells/09_evaluate.py',
      'scripts/colab_cells/10_finalize.py','scripts/colab_cells/11_download_or_resume.py'}
    req_data={'dataset/digiface/processed_320/manifest.jsonl','dataset/digiface/splits/train.jsonl','dataset/digiface/splits/validation.jsonl','dataset/digiface/splits/test.jsonl','dataset/digiface/splits/labels.json','dataset/digiface/splits/split_summary.json','reports/digiface_ruda_acceptance.json'}
    crops=[p for p in DATA_BUNDLE['declared'] if p.startswith('dataset/digiface/processed_320/') and p.lower().endswith('.jpg')]
    if req_code-set(CODE_BUNDLE['declared']) or req_data-set(DATA_BUNDLE['declared']) or len(crops)!=7182: raise ValueError(f'Bundle contents invalid: missing_code={sorted(req_code-set(CODE_BUNDLE["declared"]))}, missing_data={sorted(req_data-set(DATA_BUNDLE["declared"]))}, crops={len(crops)}')
    shared=set(CODE_BUNDLE['declared'])&set(DATA_BUNDLE['declared'])
    if shared!={'reports/digiface_ruda_acceptance.json'} or CODE_BUNDLE['declared']['reports/digiface_ruda_acceptance.json']['sha256']!=DATA_BUNDLE['declared']['reports/digiface_ruda_acceptance.json']['sha256']: raise ValueError('R-UDA records in code/data bundles differ.')
    total=CODE_BUNDLE['expanded']+DATA_BUNDLE['expanded']; free=shutil.disk_usage(CONTENT_ROOT).free
    if free<total+2*1024**3: raise OSError(f'Insufficient /content space: expanded={total}, reserve=2 GiB, free={free}')
    if CANONICAL_ROOT.exists():
        PROJECT_ROOT=CONTENT_ROOT/f'PBL4_ArcFace_Training_autofix_{RUN_ID}'
        while PROJECT_ROOT.exists(): PROJECT_ROOT=CONTENT_ROOT/f'PBL4_ArcFace_Training_autofix_{RUN_ID}_{uuid.uuid4().hex[:4]}'
    else: PROJECT_ROOT=CANONICAL_ROOT
    stage=CONTENT_ROOT/('.pbl4_stage_'+uuid.uuid4().hex); stage.mkdir()
    try:
        seen={}
        for bundle in (CODE_BUNDLE,DATA_BUNDLE):
            with zipfile.ZipFile(bundle['path'],'r') as z:
                for rel,row in bundle['declared'].items():
                    pure=safe_member(rel); target=stage.joinpath(*pure.parts)
                    if stage not in target.resolve().parents: raise ValueError(f'Path escapes staging: {rel}')
                    duplicate=rel in seen
                    if duplicate and seen[rel]!=row['sha256']: raise ValueError(f'Conflicting duplicate file: {rel}')
                    h=hashlib.sha256(); size=0
                    with z.open(bundle['members'][rel],'r') as source:
                        if duplicate:
                            for b in iter(lambda:source.read(1024*1024),b''): h.update(b); size+=len(b)
                        else:
                            target.parent.mkdir(parents=True,exist_ok=True)
                            with target.open('xb') as sink:
                                for b in iter(lambda:source.read(1024*1024),b''): h.update(b); size+=len(b); sink.write(b)
                    if size!=int(row['bytes']) or h.hexdigest().lower()!=row['sha256'].lower(): raise ValueError(f'SHA/size changed during extraction: {rel}')
                    seen[rel]=row['sha256']
            (stage/bundle['manifest_name']).write_text(json.dumps(bundle['manifest'],ensure_ascii=False,indent=2),encoding='utf-8')
        verify_extracted(stage); os.replace(stage,PROJECT_ROOT)
    except Exception:
        shutil.rmtree(stage,ignore_errors=True); raise
    print('Safe extraction complete:',PROJECT_ROOT)
    print('Archive SHA-256:',json.dumps({'code':CODE_BUNDLE['archive_sha256'],'dataset':DATA_BUNDLE['archive_sha256']}))
os.chdir(PROJECT_ROOT); sys.path.insert(0,str(PROJECT_ROOT))

# At most one manually staged result/resume ZIP; importer checks CRC and every manifest SHA.
resume_archives=[]
for p in sorted(CONTENT_ROOT.glob('*.zip')):
    try:
        with zipfile.ZipFile(p,'r') as z:
            matched=set(z.namelist())&{'GPU_HANDOFF_MANIFEST.json','GPU_RESUME_MANIFEST.json'}
            if matched:
                if len(matched)!=1: raise ValueError(f'Ambiguous resume manifest: {p.name}')
                bad=z.testzip()
                if bad: raise ValueError(f'Resume ZIP CRC failure at {bad}')
                resume_archives.append(p)
    except zipfile.BadZipFile: continue
if len(resume_archives)>1: raise ValueError('Stage at most one GPU result/resume ZIP.')
if resume_archives:
    archive=resume_archives[0]; dest=PROJECT_ROOT/'colab_resume'/file_hash(archive)[:16]
    command=[sys.executable,'scripts/import_gpu_handoff.py','--archive',str(archive),'--destination',str(dest)]
    proc=subprocess.run(command,cwd=PROJECT_ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    print('resume importer cwd=',PROJECT_ROOT,'returncode=',proc.returncode,'\nstdout:\n',proc.stdout,'\nstderr:\n',proc.stderr)
    if proc.returncode: raise RuntimeError(f'Resume ZIP import failed ({proc.returncode})\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}')
    RESUME_METADATA=json.loads(proc.stdout); RESUME_LATEST=Path(RESUME_METADATA['latest']).resolve(); RESUME_BEST=Path(RESUME_METADATA['best']).resolve()
    if not RESUME_LATEST.is_file() or not RESUME_BEST.is_file(): raise FileNotFoundError('Resume ZIP did not restore latest.pt and best.pt.')
    RESUME_DIR=RESUME_LATEST.parent
STATE_PATH=PROJECT_ROOT/'results/metadata/active_colab_run.json'
ACTIVE_STATE=json.loads(STATE_PATH.read_text(encoding='utf-8')) if STATE_PATH.is_file() else {}
prior_id=ACTIVE_STATE.get('run_id')
if prior_id:
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',str(prior_id)): raise ValueError('Unsafe RUN_ID in saved metadata.')
    RUN_ID=str(prior_id)
if RESUME_METADATA and RESUME_METADATA.get('run_id'):
    source_id=str(RESUME_METADATA['run_id'])
    if prior_id and str(prior_id)!=source_id: raise ValueError('RUN_ID in saved metadata conflicts with resume ZIP; no run state was merged.')
    RUN_ID=source_id
ACTIVE_STATE.update({'run_id':RUN_ID,'project_root':str(PROJECT_ROOT),'resume_source':str(resume_archives[0]) if resume_archives else None})
STATE_PATH.parent.mkdir(parents=True,exist_ok=True); temp=STATE_PATH.with_name(STATE_PATH.name+'.tmp')
temp.write_text(json.dumps(ACTIVE_STATE,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.replace(temp,STATE_PATH)
print('BOOTSTRAP=PASS','PROJECT_ROOT=',PROJECT_ROOT,'RUN_ID=',RUN_ID,'resume=',bool(RESUME_LATEST))
print('No data download/upload, Drive mount, or production access.')
