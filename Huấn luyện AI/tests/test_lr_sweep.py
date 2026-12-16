from __future__ import annotations

import unittest
from pathlib import Path

from src.config import load_yaml
from scripts.run_lr_sweep import ARCFACE_HEAD_LR, ROOT, TRIALS, audit_train_validation, choose_batch


class ArcFaceLRSweepTests(unittest.TestCase):
    def test_three_candidates_have_the_requested_stages_and_backbone_rates(self):
        expected = {
            "A_layer4_lr1e-5": ("layer4", 1e-5),
            "B_layer4_lr3e-6": ("layer4", 3e-6),
            "C_layer3_lr1e-6": ("layer3", 1e-6),
        }
        self.assertEqual(set(TRIALS), set(expected))
        for name, (stage, rate) in expected.items():
            filename, actual_stage, actual_rate = TRIALS[name]
            config = load_yaml(ROOT / "configs/lr_sweep" / filename)
            self.assertEqual(actual_stage, stage)
            self.assertEqual(actual_rate, rate)
            self.assertEqual(config["train_from"], stage)
            self.assertEqual(config["backbone_learning_rate"], rate)
            self.assertEqual(config["arcface_head_learning_rate"], ARCFACE_HEAD_LR)
            self.assertFalse(config["train_embedding_neck"])
            self.assertEqual(config["seed"], 20261122)
            self.assertEqual(config["epochs"], 10)
            self.assertEqual(config["early_stopping_patience"], 3)

    def test_arcface_head_rate_is_held_constant_to_isolate_backbone_sweep(self):
        head_rates = {
            load_yaml(ROOT / "configs/lr_sweep" / filename)["arcface_head_learning_rate"]
            for filename, _, _ in TRIALS.values()
        }
        self.assertEqual(head_rates, {ARCFACE_HEAD_LR})

    def test_vram_profile_preserves_effective_batch_and_has_safety_floor(self):
        batch, accumulation, gib = choose_batch(int(16 * 1024**3))
        self.assertEqual((batch, accumulation), (8, 2))
        self.assertEqual(batch * accumulation, 16)
        self.assertAlmostEqual(gib, 16.0)
        self.assertEqual(choose_batch(int(9 * 1024**3))[:2], (4, 4))
        self.assertEqual(choose_batch(int(7 * 1024**3))[:2], (2, 8))
        with self.assertRaisesRegex(RuntimeError, "6 GiB floor"):
            choose_batch(int(5 * 1024**3))

    def test_actual_train_validation_manifest_preflight_never_opens_test(self):
        result = audit_train_validation()
        self.assertEqual(result["state"], "DATA_AND_WEIGHT_PREFLIGHT_PASS")
        self.assertEqual((result["train_images"], result["train_identities"]), (4309, 60))
        self.assertEqual((result["validation_rows"], result["validation_identities"]), (60, 20))
        self.assertFalse(result["test_manifest_opened"])
        self.assertEqual(result["train_validation_identity_overlap"], 0)
        self.assertEqual(result["train_validation_path_hash_overlap"], 0)


if __name__ == "__main__":
    unittest.main()
