import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data.audit import audit_dataset, perceptual_hash


class DatasetAuditTests(unittest.TestCase):
    def test_images_duplicates_and_quality_are_reported_without_deletion(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "raw"
            (root / "person_0001").mkdir(parents=True)
            (root / "person_0002").mkdir()
            rng = np.random.default_rng(12)
            image = rng.integers(60, 210, (112, 112, 3), dtype=np.uint8)
            cv2.imwrite(str(root / "person_0001" / "img_001.jpg"), image)
            cv2.imwrite(str(root / "person_0001" / "img_002.jpg"), image)
            (root / "person_0001" / "broken.jpg").write_bytes(b"broken")
            report = audit_dataset(root)
            self.assertEqual(report["identity_count"], 2)
            self.assertEqual(report["image_count"], 3)
            self.assertEqual(report["readable_image_count"], 2)
            self.assertEqual(report["unreadable_image_count"], 1)
            self.assertEqual(len(report["exact_duplicate_groups"]), 1)
            self.assertTrue(all(row["face_count"] is None for row in report["images"]))
            self.assertTrue((root / "person_0001" / "img_001.jpg").is_file())

    def test_phash_is_stable(self):
        image = np.zeros((112, 112, 3), dtype=np.uint8)
        image[:, 56:] = 255
        self.assertEqual(perceptual_hash(image), perceptual_hash(image.copy()))


if __name__ == "__main__":
    unittest.main()
