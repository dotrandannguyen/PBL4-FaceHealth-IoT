from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_pipeline import _state, _valid_comparison


class PipelineHelperTests(unittest.TestCase):
    def test_existing_state_is_reused_only_when_valid(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'result.json'
            path.write_text(json.dumps({'state':'VERIFIED'}), encoding='utf-8')
            self.assertTrue(_state(path, 'VERIFIED'))
            self.assertFalse(_state(path, 'FAILED'))

    def test_comparison_requires_validation_calibrated_threshold(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'comparison.json'
            path.write_text(json.dumps({'state':'EVALUATED','target_split':'test',
                                        'threshold_calibrated_on':'validation only'}), encoding='utf-8')
            self.assertTrue(_valid_comparison(path,'test'))
            self.assertFalse(_valid_comparison(path,'validation'))
            path.write_text(json.dumps({'state':'EVALUATED','target_split':'test',
                                        'threshold_calibrated_on':'test'}), encoding='utf-8')
            self.assertFalse(_valid_comparison(path,'test'))


if __name__ == '__main__':
    unittest.main()
