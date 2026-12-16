import unittest
from scripts.finalize_gpu_handoff import finalize


class GPUHandoffFinalizerTests(unittest.TestCase):
    def test_rejects_unsafe_run_id_before_reading_artifacts(self):
        with self.assertRaisesRegex(ValueError,'run_id'):
            finalize('../outside','missing.yaml','missing.yaml','missing.json','missing.json',
                     'missing.csv','missing.json','missing.json')

    def test_rejects_unsupported_test_state(self):
        with self.assertRaisesRegex(ValueError,'test_state'):
            finalize('safe_run','missing.yaml','missing.yaml','missing.json','missing.json',
                     'missing.csv','missing.json','missing.json',test_state='FINAL')


if __name__=='__main__':
    unittest.main()
