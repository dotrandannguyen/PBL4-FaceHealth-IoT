from __future__ import annotations
import argparse, hashlib, json, os, re, stat, zipfile
from pathlib import Path, PurePosixPath

RESULT_MANIFESTS={"GPU_HANDOFF_MANIFEST.json":"GPU_RESULTS_HANDOFF",
                   "GPU_RESUME_MANIFEST.json":"GPU_RESUME_CHECKPOINTS"}


def safe_rel(name):
    if not isinstance(name,str) or not name or chr(92) in name or '\x00' in name:
        raise ValueError(f'Unsafe handoff ZIP path: {name!r}')
    path=PurePosixPath(name)
    if path.is_absolute() or any(part in {'','.','..'} for part in path.parts):
        raise ValueError(f'Unsafe handoff ZIP path: {name!r}')
    if path.parts and (':' in path.parts[0] or path.parts[0].startswith('~')):
        raise ValueError(f'Unsafe handoff ZIP path: {name!r}')
    return path

def digest_stream(stream, target=None):
    digest=hashlib.sha256(); size=0
    while True:
        chunk=stream.read(1024*1024)
        if not chunk: break
        digest.update(chunk);size+=len(chunk)
        if target is not None: target.write(chunk)
    return size,digest.hexdigest()

def file_sha256(path):
    with Path(path).open('rb') as stream:
        return digest_stream(stream)[1]

def import_resume(archive_path,destination):
    archive_path=Path(archive_path).resolve();destination=Path(destination).resolve()
    archive_sha256=file_sha256(archive_path)
    root=Path(__file__).resolve().parents[1]
    if root not in destination.parents:
        raise ValueError('Resume destination must remain inside the training project.')
    with zipfile.ZipFile(archive_path,'r') as archive:
        infos=archive.infolist();files={};folded=set();total=0
        for info in infos:
            name=info.filename[:-1] if info.is_dir() and info.filename.endswith('/') else info.filename
            safe_rel(name)
            mode=(info.external_attr>>16)&0o170000
            if mode==stat.S_IFLNK or info.flag_bits&1: raise ValueError(f'Unsafe ZIP member: {name}')
            if info.is_dir(): continue
            if name.casefold() in folded: raise ValueError(f'Duplicate ZIP member: {name}')
            folded.add(name.casefold());files[name]=info;total+=info.file_size
        if total>5*1024**3: raise ValueError('Result ZIP exceeds 5 GiB expanded-size safety limit.')
        bad=archive.testzip()
        if bad: raise ValueError(f'CRC failure in result ZIP member: {bad}')
        manifest_names=[name for name in RESULT_MANIFESTS if name in files]
        if len(manifest_names)!=1: raise ValueError('GPU handoff/resume manifest is missing or ambiguous.')
        manifest_name=manifest_names[0]
        manifest=json.loads(archive.read(manifest_name).decode('utf-8'))
        if manifest.get('bundle_type')!=RESULT_MANIFESTS[manifest_name]: raise ValueError('Wrong GPU result/resume bundle type.')
        rows=manifest.get('files',[]);declared={}
        for row in rows:
            name=str(row['path']);safe_rel(name)
            if name in declared: raise ValueError(f'Duplicate manifest path: {name}')
            if not re.fullmatch(r'[0-9a-fA-F]{64}',str(row.get('sha256',''))): raise ValueError(f'Bad hash in manifest: {name}')
            declared[name]=row
        if set(files)!=set(declared)|{manifest_name}:
            raise ValueError('Result ZIP members do not match the manifest.')
        selected={'resume/checkpoints/latest.pt','resume/checkpoints/best.pt'}
        if not selected<=set(declared): raise ValueError('Result ZIP lacks latest.pt or best.pt.')
        run_id=manifest.get('run_id') or manifest.get('experiment_run_id')
        if run_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',str(run_id)):
            raise ValueError('Resume bundle contains an unsafe run_id.')
        if destination.exists():
            marker=destination/'GPU_IMPORT_METADATA.json'
            if not marker.is_file(): raise FileExistsError(f'Preserving existing resume import without verification metadata: {destination}')
            existing=json.loads(marker.read_text(encoding='utf-8'))
            if existing.get('source_archive_sha256')!=archive_sha256:
                raise FileExistsError(f'Preserving resume import from a different archive: {destination}')
            for name in selected:
                relative=safe_rel(name)
                target=destination.joinpath(*relative.parts)
                if not target.is_file() or file_sha256(target)!=declared[name]['sha256']:
                    raise ValueError(f'Existing imported checkpoint failed integrity verification: {name}')
            return {'state':'RESUME_CHECKPOINTS_VERIFIED','latest':str(destination/'resume/checkpoints/latest.pt'),
                    'best':str(destination/'resume/checkpoints/best.pt'),'run_id':run_id,
                    'source_bundle_type':manifest.get('bundle_type'),'source_archive_sha256':archive_sha256,
                    'reused_existing_import':True,'automatic_upload':False}
        staging=destination.with_name(destination.name+'.staging')
        if staging.exists(): raise FileExistsError(f'Preserving temporary resume staging path: {staging}')
        staging.mkdir(parents=True)
        try:
            for name,row in sorted(declared.items()):
                target=None
                if name in selected:
                    target=staging.joinpath(*safe_rel(name).parts)
                    if staging not in target.parents: raise ValueError(f'Resume path escapes destination: {name}')
                    target.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(files[name],'r') as source:
                    if target is None:
                        size,digest=digest_stream(source)
                    else:
                        with target.open('xb') as sink: size,digest=digest_stream(source,sink)
                if size!=int(row['bytes']) or digest.lower()!=row['sha256'].lower():
                    raise ValueError(f'Handoff file failed size/hash verification: {name}')
            os.replace(staging,destination)
            marker={'state':'RESUME_CHECKPOINTS_VERIFIED','source_archive_sha256':archive_sha256,
                    'run_id':run_id,'source_bundle_type':manifest.get('bundle_type'),
                    'checkpoint_sha256':{name:declared[name]['sha256'] for name in sorted(selected)}}
            (destination/'GPU_IMPORT_METADATA.json').write_text(json.dumps(marker,indent=2),encoding='utf-8')
        except Exception:
            import shutil
            shutil.rmtree(staging,ignore_errors=True)
            raise
    return {'state':'RESUME_CHECKPOINTS_VERIFIED','latest':str(destination/'resume/checkpoints/latest.pt'),
            'best':str(destination/'resume/checkpoints/best.pt'),'run_id':run_id,
            'source_bundle_type':manifest.get('bundle_type'),'source_archive_sha256':archive_sha256,
            'reused_existing_import':False,'automatic_upload':False}

def main():
    parser=argparse.ArgumentParser(description='Verify and import resume checkpoints from a GPU result handoff ZIP')
    parser.add_argument('--archive',required=True,type=Path);parser.add_argument('--destination',required=True,type=Path)
    args=parser.parse_args();print(json.dumps(import_resume(args.archive,args.destination),indent=2))
    return 0
if __name__=='__main__': raise SystemExit(main())
