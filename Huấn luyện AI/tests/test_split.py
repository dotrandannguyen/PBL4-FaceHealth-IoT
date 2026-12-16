import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data.split import make_splits
from src.utils.io import read_jsonl


class SplitTests(unittest.TestCase):
    def _inputs(self, root: Path, identity_count: int = 12):
        rows = []
        sessions = []
        for person in range(identity_count):
            for session in ("day_a", "day_b"):
                for image_index in (1, 2):
                    source = f"person_{person:04d}/{session}/img_{image_index}.jpg"
                    processed = f"person_{person:04d}/{session}/img_{image_index}__jpg.jpg"
                    rows.append({"identity": f"person_{person:04d}",
                                 "source_rel": source, "processed_rel": processed})
                    sessions.append({"path": source, "session_id": session})
        manifest = root / "processed.jsonl"
        manifest.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        session_path = root / "sessions.csv"
        with session_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["path", "session_id"])
            writer.writeheader()
            writer.writerows(sessions)
        return manifest, session_path

    def test_identity_and_session_disjoint_splits_are_reproducible(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, sessions = self._inputs(root)
            first = make_splits(manifest, sessions, root / "out_a", seed=7)
            second = make_splits(manifest, sessions, root / "out_b", seed=7)
            self.assertIn(first["state"], {"READY", "READY_WITH_WARNINGS"})
            train = read_jsonl(root / "out_a/train.jsonl")
            validation = read_jsonl(root / "out_a/validation.jsonl")
            test = read_jsonl(root / "out_a/test.jsonl")
            train_ids = {row["identity"] for row in train}
            validation_ids = {row["identity"] for row in validation}
            test_ids = {row["identity"] for row in test}
            self.assertFalse(train_ids & validation_ids)
            self.assertFalse(train_ids & test_ids)
            self.assertFalse(validation_ids & test_ids)
            for rows in (validation, test):
                registered = {row["identity"] for row in rows if row["role"] in {"gallery", "probe"}}
                for identity in registered:
                    gallery_sessions = {row["session_id"] for row in rows
                                        if row["identity"] == identity and row["role"] == "gallery"}
                    probe_sessions = {row["session_id"] for row in rows
                                      if row["identity"] == identity and row["role"] == "probe"}
                    self.assertTrue(gallery_sessions)
                    self.assertTrue(probe_sessions)
                    self.assertFalse(gallery_sessions & probe_sessions)
            self.assertEqual(first["identity_counts_by_role"], second["identity_counts_by_role"])
            self.assertEqual((root / "out_a/train.jsonl").read_text(),
                             (root / "out_b/train.jsonl").read_text())

    def test_too_few_identities_warn_and_do_not_write_splits(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, sessions = self._inputs(root, identity_count=4)
            result = make_splits(manifest, sessions, root / "out", seed=7)
            self.assertEqual(result["state"], "INSUFFICIENT_DATA")
            self.assertFalse(result["split_files_written"])
            self.assertFalse((root / "out/train.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
