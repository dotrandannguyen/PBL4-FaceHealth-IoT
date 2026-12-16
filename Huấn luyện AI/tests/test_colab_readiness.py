from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class ColabReadinessTests(unittest.TestCase):
    def test_all_18_notebook_cells_compile_in_order(self):
        notebook_path = ROOT / 'notebooks/digiface_arcface_colab_gpu.ipynb'
        notebook = json.loads(notebook_path.read_text(encoding='utf-8'))
        self.assertEqual(notebook['nbformat'], 4)
        self.assertEqual(len(notebook['cells']), 18)
        for index, cell in enumerate(notebook['cells']):
            if cell['cell_type'] == 'code':
                compile(''.join(cell['source']), f'{notebook_path}:cell-{index}', 'exec')

    def test_notebook_has_gates_resume_oom_validation_test_lock_and_export(self):
        notebook = json.loads((ROOT / 'notebooks/digiface_arcface_colab_gpu.ipynb').read_text(encoding='utf-8'))
        code = '\n'.join(''.join(cell.get('source', [])) for cell in notebook['cells'])
        for required in ('I_CONFIRM_CLOUD_PROCESSING_IS_APPROVED_UNDER_R_UDA',
                         'CODE_BUNDLE_MANIFEST.json','DIGIFACE_DATA_BUNDLE_MANIFEST.json',
                         'resume_best_from','MAX_OOM_RETRIES=2','scripts/train.py',
                         'scripts/verify_onnx_real_images.py','scripts/freeze_selection.py',
                         'LOCK_VALIDATION_AND_RUN_EXPLORATORY_TEST','scripts/finalize_gpu_handoff.py',
                         'GPU_HANDOFF_MANIFEST.json','GPU_RESUME_MANIFEST.json',
                         'scripts/export_resume_bundle.py','--dataset-audit', 'files.download'):
            self.assertIn(required, code)
        self.assertIn("'validation only'", code)
        self.assertIn("TEST_STATE='SKIPPED'", code)

    def test_notebook_does_not_auto_upload_or_fetch_data(self):
        notebook = json.loads((ROOT / 'notebooks/digiface_arcface_colab_gpu.ipynb').read_text(encoding='utf-8'))
        code = '\n'.join(''.join(cell.get('source', [])) for cell in notebook['cells'] if cell['cell_type'] == 'code').lower()
        for forbidden in ('files.upload(', 'drive.mount(', 'requests.get(', 'gdown', 'wget ', 'curl '):
            self.assertNotIn(forbidden, code)
        self.assertIn('files.download(', code)

    def test_colab_requirements_do_not_replace_torch_and_allow_current_numpy(self):
        requirements = (ROOT / 'requirements-colab.txt').read_text(encoding='utf-8').lower()
        self.assertNotIn('torch==', requirements)
        self.assertNotIn('\ntorch\n', '\n' + requirements)
        self.assertIn('numpy>=1.26,<3', requirements)
        self.assertIn('onnxruntime', requirements)
        self.assertIn('opencv-python-headless', requirements)


if __name__ == '__main__':
    unittest.main()
