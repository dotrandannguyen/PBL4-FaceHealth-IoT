from pathlib import Path
import ast
import json
import unittest

ROOT=Path(__file__).resolve().parents[1]
NOTEBOOK=ROOT/'notebooks/digiface_arcface_colab_gpu_AUTOFIX.ipynb'
CELL_FILES=[
 'scripts/colab_cells/01_bootstrap.py','scripts/colab_cells/02_environment.py',
 'scripts/colab_cells/03_dataset.py','scripts/colab_cells/04_verify_weights.py',
 'scripts/colab_cells/05_train.py','scripts/colab_cells/06_validation.py',
 'scripts/colab_cells/07_model_selection.py','scripts/colab_cells/08_export.py',
 'scripts/colab_cells/09_evaluate.py','scripts/colab_cells/10_finalize.py',
 'scripts/colab_cells/11_download_or_resume.py']

class ColabAutoFixNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook=json.loads(NOTEBOOK.read_text(encoding='utf-8'))
        cls.codes=[c for c in cls.notebook['cells'] if c['cell_type']=='code']
        cls.source=[''.join(c['source']) for c in cls.codes]
        cls.code='\n'.join(cls.source)

    def test_has_eleven_code_stages_and_all_compile(self):
        self.assertEqual(self.notebook['nbformat'],4)
        self.assertEqual(len(self.codes),11)
        for index,source in enumerate(self.source,1):
            compile(source,f'{NOTEBOOK}:stage-{index}','exec')

    def test_notebook_is_built_from_the_checked_in_cell_sources(self):
        self.assertEqual(len(CELL_FILES),len(self.source))
        for index,relative in enumerate(CELL_FILES):
            self.assertEqual(self.source[index],(ROOT/relative).read_text(encoding='utf-8'),relative)

    def test_run_id_is_initialized_before_other_cell_uses_and_never_replaced(self):
        bootstrap=self.source[0]
        self.assertLess(bootstrap.index('RUN_ID=time.strftime'),bootstrap.index('ACTIVE_STATE.update'))
        self.assertIn("RUN_ID=str(prior_id)",bootstrap)
        self.assertIn("RUN_ID=source_id",bootstrap)
        for source in self.source[1:]:
            stored=[node for node in ast.walk(ast.parse(source)) if isinstance(node,ast.Name) and node.id=='RUN_ID' and isinstance(node.ctx,ast.Store)]
            self.assertEqual(stored,[],'later notebook stages must use, not replace, RUN_ID')
        self.assertIn("'experiment_run_id':RUN_ID",self.code)

    def test_gpu_memory_is_assigned_before_batch_selection(self):
        env=self.source[1]; train=self.source[4]
        self.assertIn('GPU_FREE_GIB=torch.cuda.mem_get_info(0)[0]/1024**3',env)
        self.assertLess(train.index('if GPU_FREE_GIB>=24'),train.index('MAX_OOM_RETRIES=2'))
        self.assertIn('GPU_TOTAL_GIB=torch.cuda.get_device_properties(0).total_memory/1024**3',env)

    def test_verifier_uses_real_cli_workdir_paths_and_full_diagnostics(self):
        verifier=self.source[3]
        self.assertIn("'scripts/verify_weights.py'",verifier)
        self.assertIn("'--weights',str(ORIGINAL_WEIGHTS)",verifier)
        self.assertIn("'--output',str(WEIGHT_REPORT)",verifier)
        self.assertIn('cwd=PROJECT_ROOT',verifier)
        env=self.source[1]
        self.assertIn('capture_output=True',env)
        self.assertIn('proc.stdout',env)
        self.assertIn('proc.stderr',env)
        self.assertIn('returncode',env)

    def test_bootstrap_is_restart_safe_and_validates_archives_before_extracting(self):
        bootstrap=self.source[0]
        for token in ('PBL4_COLAB_CONTENT_ROOT','EXPECTED_DATASET_ZIP_SHA256','z.testzip()',
                      'safe_member','manifest','os.replace(stage,PROJECT_ROOT)',
                      'PBL4_ArcFace_Training_autofix_','No data download/upload'):
            self.assertIn(token,bootstrap)
        self.assertIn('Colab runtime reset deletes /content',bootstrap)
        self.assertIn('I_CONFIRM_CLOUD_PROCESSING_IS_APPROVED_UNDER_R_UDA',bootstrap)

    def test_stage_order_trains_validates_selects_exports_compares_and_locks_before_test(self):
        self.assertIn('scripts/train.py',self.source[4])
        self.assertIn('selected_validation_metrics',self.source[5])
        self.assertIn('MODEL_SELECTION_FROZEN',self.source[8])
        self.assertIn('scripts/export_onnx.py',self.source[7])
        self.assertLess(self.source[8].index('freeze_selection.py'),self.source[8].index("'--split','test'"))
        self.assertIn('validation_comparison',self.source[8])
        self.assertIn('selection_decision',self.source[8])

    def test_no_automatic_upload_or_cloud_fetch(self):
        code=self.code.lower()
        for forbidden in ('files.upload(', 'drive.mount(', 'requests.get(', 'gdown', 'wget ', 'curl ', 'files.upload'):
            self.assertNotIn(forbidden,code)
        self.assertIn('files.download(',code)

    def test_requirements_do_not_replace_colab_torch(self):
        req=(ROOT/'requirements-colab.txt').read_text(encoding='utf-8').lower()
        self.assertNotIn('torch==',req); self.assertNotIn('\ntorch\n','\n'+req)
        self.assertIn('numpy>=1.26,<3',req); self.assertIn('onnxruntime',req)
        self.assertIn('opencv-python-headless',req)

if __name__=='__main__': unittest.main()
