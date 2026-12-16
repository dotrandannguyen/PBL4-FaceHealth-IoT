from __future__ import annotations

import random
import unittest

import numpy as np
import torch
from torch import nn

from src.config import validate_train_config
from src.training.train import (
    build_optimizer,
    capture_training_rng_state,
    configure_trainable_layers,
    restore_training_rng_state,
)


class DummyIResNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.layer1 = nn.Sequential(nn.Linear(4, 4))
        self.layer2 = nn.Sequential(nn.Linear(4, 4))
        self.layer3 = nn.Sequential(nn.Linear(4, 4))
        self.layer4 = nn.Sequential(nn.Linear(4, 4))
        self.bn2 = nn.BatchNorm1d(4)
        self.fc = nn.Linear(4, 4)
        self.features = nn.Linear(4, 4)


class ArcFaceSweepConfigurationTests(unittest.TestCase):
    def test_layer4_mode_updates_only_layer4_when_neck_is_frozen(self):
        model = DummyIResNet()
        names = configure_trainable_layers(model, "partial", "layer4", train_embedding_neck=False)
        self.assertTrue(names)
        self.assertTrue(all(name.startswith("layer4.") for name in names))
        self.assertFalse(any(parameter.requires_grad for name, parameter in model.named_parameters()
                             if not name.startswith("layer4.")))

    def test_layer3_mode_updates_layer3_and_layer4_but_not_embedding_neck(self):
        model = DummyIResNet()
        names = configure_trainable_layers(model, "partial", "layer3", train_embedding_neck=False)
        self.assertTrue(names)
        self.assertTrue(all(name.startswith(("layer3.", "layer4.")) for name in names))
        self.assertFalse(any(parameter.requires_grad for name, parameter in model.named_parameters()
                             if name.startswith(("layer1.", "layer2.", "bn2.", "fc.", "features."))))

    def test_legacy_neck_tuning_remains_opt_in_by_legacy_default(self):
        model = DummyIResNet()
        names = configure_trainable_layers(model, "partial", "layer4")
        self.assertIn("bn2.weight", names)
        self.assertIn("fc.weight", names)
        self.assertIn("features.bias", names)

    def test_optimizer_keeps_backbone_and_arcface_head_learning_rates_separate(self):
        model = DummyIResNet()
        configure_trainable_layers(model, "partial", "layer4", train_embedding_neck=False)
        head = nn.Linear(4, 3)
        optimizer = build_optimizer(model, head, "adamw", 1e-5, 2e-5, 5e-4)
        self.assertEqual(len(optimizer.param_groups), 2)
        self.assertEqual(optimizer.param_groups[0]["lr"], 1e-5)
        self.assertEqual(optimizer.param_groups[1]["lr"], 2e-5)
        self.assertEqual(optimizer.param_groups[0]["params"], list(model.layer4.parameters()))
        self.assertEqual(optimizer.param_groups[1]["params"], list(head.parameters()))

    def test_config_accepts_separate_learning_rates_without_legacy_learning_rate(self):
        validate_train_config({
            "seed": 1, "device": "cuda", "dataset_root": "data", "split_root": "split",
            "original_weights": "model.onnx", "compatibility_report": "verified.json",
            "epochs": 3, "batch_size": 8, "optimizer": "adamw", "weight_decay": 0.0,
            "freeze_mode": "partial", "train_from": "layer4",
            "backbone_learning_rate": 1e-5, "arcface_head_learning_rate": 1e-5,
            "train_embedding_neck": False,
        })

    def test_resume_rng_state_restores_python_numpy_and_torch(self):
        random.seed(17)
        np.random.seed(17)
        torch.manual_seed(17)
        state = capture_training_rng_state()
        expected = (random.random(), float(np.random.random()), torch.rand(1))
        random.seed(4)
        np.random.seed(4)
        torch.manual_seed(4)
        restore_training_rng_state(state)
        actual = (random.random(), float(np.random.random()), torch.rand(1))
        self.assertEqual(expected[0], actual[0])
        self.assertEqual(expected[1], actual[1])
        self.assertTrue(torch.equal(expected[2], actual[2]))


if __name__ == "__main__":
    unittest.main()
