import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import torch
from scripts.export_resume_bundle import export_resume_bundle
from scripts.import_gpu_handoff import import_resume


def create_handoff(path, tamper_non_resume=False, manifest_name='GPU_HANDOFF_MANIFEST.json', bundle_type='GPU_RESULTS_HANDOFF'):
    contents={
        'resume/checkpoints/latest.pt':b'latest-checkpoint-fixture',
        'resume/checkpoints/best.pt':b'best-checkpoint-fixture',
        'reports/summary.txt':b'non-sensitive fixture',
    }
    rows=[{'path':name,'bytes':len(value),'sha256':hashlib.sha256(value).hexdigest()}
          for name,value in contents.items()]
    manifest={'bundle_type':bundle_type,'run_id':'sample_gpu_run','files':rows}
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,value in contents.items():
            archive.writestr(name,b'changed-after-manifest' if tamper_non_resume and name.startswith('reports/') else value)
        archive.writestr(manifest_name,json.dumps(manifest))


class ResumeImportTests(unittest.TestCase):
    def test_imports_only_verified_checkpoint_pair(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory);archive=folder/'handoff.zip';destination=folder/'imported'
            create_handoff(archive)
            result=import_resume(archive,destination)
            self.assertEqual(result['state'],'RESUME_CHECKPOINTS_VERIFIED')
            self.assertEqual((destination/'resume/checkpoints/latest.pt').read_bytes(),b'latest-checkpoint-fixture')
            self.assertEqual((destination/'resume/checkpoints/best.pt').read_bytes(),b'best-checkpoint-fixture')
            self.assertFalse((destination/'reports/summary.txt').exists())

    def test_same_resume_archive_is_idempotent_but_preserves_source_identity(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory);archive=folder/'resume.zip';destination=folder/'imported'
            create_handoff(archive,manifest_name='GPU_RESUME_MANIFEST.json',bundle_type='GPU_RESUME_CHECKPOINTS')
            first=import_resume(archive,destination);second=import_resume(archive,destination)
            self.assertEqual(first['run_id'],'sample_gpu_run')
            self.assertEqual(second['run_id'],'sample_gpu_run')
            self.assertTrue(second['reused_existing_import'])
            self.assertEqual(first['source_archive_sha256'],second['source_archive_sha256'])

    def test_different_archive_cannot_reuse_an_existing_resume_destination(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory);archive=folder/'resume.zip';different=folder/'other.zip';destination=folder/'imported'
            create_handoff(archive,manifest_name='GPU_RESUME_MANIFEST.json',bundle_type='GPU_RESUME_CHECKPOINTS')
            import_resume(archive,destination)
            create_handoff(different,manifest_name='GPU_RESUME_MANIFEST.json',bundle_type='GPU_RESUME_CHECKPOINTS')
            different.write_bytes(different.read_bytes()+b'archive-identity-change')
            with self.assertRaisesRegex(FileExistsError,'different archive'):
                import_resume(different,destination)

    def test_rejects_hash_mismatch_in_any_manifest_entry(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory);archive=folder/'tampered.zip';destination=folder/'imported'
            create_handoff(archive,tamper_non_resume=True)
            with self.assertRaisesRegex(ValueError,'Handoff file failed'):
                import_resume(archive,destination)
            self.assertFalse(destination.exists())

    def test_imports_resume_only_bundle_manifest(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory);archive=folder/'resume.zip';destination=folder/'imported'
            create_handoff(archive,manifest_name='GPU_RESUME_MANIFEST.json',bundle_type='GPU_RESUME_CHECKPOINTS')
            result=import_resume(archive,destination)
            self.assertEqual(result['state'],'RESUME_CHECKPOINTS_VERIFIED')

    def test_resume_bundle_export_and_import_validates_best_latest_pair(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=root/'tests') as directory:
            folder=Path(directory)
            common={'state':'FINE_TUNING_CHECKPOINT','source_onnx_sha256':'a'*64,
                    'identity_to_index':{'id1':0,'id2':1},'training_data_manifest_sha256':'b'*64,'experiment_run_id':'stable_gpu_run'}
            latest={**common,'epoch':3,'best_epoch':2}
            best={**common,'epoch':2,'best_epoch':2,'validation_metrics':{'macro_f1':0.4}}
            torch.save(latest,folder/'latest.pt');torch.save(best,folder/'best.pt')
            (folder/'train.yaml').write_text('epochs: 10\n',encoding='utf-8')
            output=folder/'resume.zip'
            exported=export_resume_bundle(folder/'latest.pt',folder/'best.pt',folder/'train.yaml',output)
            self.assertEqual(exported['state'],'GPU_RESUME_BUNDLE_READY')
            imported=import_resume(output,folder/'imported')
            self.assertEqual(imported['state'],'RESUME_CHECKPOINTS_VERIFIED')
            self.assertEqual(imported['run_id'],'stable_gpu_run')
            self.assertTrue((folder/'imported/resume/checkpoints/best.pt').is_file())


if __name__=='__main__':
    unittest.main()
