from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import load_yaml, validate_train_config


class ConfigTests(unittest.TestCase):
    def test_training_yaml_loads_and_validates(self):
        config = load_yaml(ROOT / "configs/train.yaml")
        validate_train_config(config)
        self.assertEqual(config["arcface_margin"], 0.5)

    def test_invalid_optimizer_is_rejected(self):
        config = load_yaml(ROOT / "configs/train.yaml")
        config["optimizer"] = "svm"
        with self.assertRaisesRegex(ValueError, "optimizer"):
            validate_train_config(config)


if __name__ == "__main__":
    unittest.main()
