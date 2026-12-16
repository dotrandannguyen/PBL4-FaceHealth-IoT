import unittest
from src.training.train import resolve_training_run_ids

class TrainingRunIdTests(unittest.TestCase):
    def test_resolves_explicit_stable_run_and_experiment_ids(self):
        self.assertEqual(resolve_training_run_ids({'run_id':'run_attempt_02','experiment_run_id':'stable_run'}),
                         ('run_attempt_02','stable_run'))
    def test_defaults_experiment_id_to_run_id(self):
        self.assertEqual(resolve_training_run_ids({'run_id':'attempt'}),('attempt','attempt'))
    def test_rejects_path_like_run_id(self):
        with self.assertRaisesRegex(ValueError,'run_id'):
            resolve_training_run_ids({'run_id':'../escape'})
    def test_rejects_path_like_experiment_id(self):
        with self.assertRaisesRegex(ValueError,'experiment_run_id'):
            resolve_training_run_ids({'run_id':'safe','experiment_run_id':'bad/id'})

if __name__=='__main__': unittest.main()
