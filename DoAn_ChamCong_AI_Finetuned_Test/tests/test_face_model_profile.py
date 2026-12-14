import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class CloneModelProfileTests(unittest.TestCase):
    def test_finetuned_is_default_and_model_namespaces_are_separate(self):
        manifest = json.loads((ROOT / "models" / "model_profiles.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest["default_profile"], "finetuned")
        self.assertFalse(manifest["attendance_writes_enabled"])
        profiles = manifest["profiles"]
        self.assertEqual(set(profiles), {"finetuned", "original"})
        self.assertEqual(profiles["finetuned"]["gallery_backend"], "php_mysql")
        self.assertEqual(profiles["original"]["gallery_backend"], "php_mysql")
        self.assertEqual(profiles["finetuned"]["gallery_database"], "doan_chamcong_ai_finetuned_test")
        self.assertEqual(profiles["original"]["gallery_database"], "doan_chamcong_ai_finetuned_test")
        self.assertNotEqual(profiles["finetuned"]["gallery_table"], profiles["original"]["gallery_table"])
        for profile in profiles.values():
            path = ROOT / profile["recognition_onnx"]
            self.assertTrue(path.is_file())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), profile["sha256"])
            self.assertEqual(len(profile["sha256"]), 64)

    def test_clone_database_and_write_guards_are_xampp_only(self):
        db = (ROOT / "Model" / "Database" / "Database.php").read_text(encoding="utf-8")
        launcher = (ROOT / "scripts" / "start_test_clone.ps1").read_text(encoding="utf-8")
        env = (ROOT / ".env.example").read_text(encoding="utf-8-sig")
        kiosk = (ROOT / "Controller" / "KioskController.php").read_text(encoding="utf-8")
        self.assertIn("doan_chamcong_ai_finetuned_test", db)
        self.assertIn("127.0.0.1", db)
        self.assertIn("3306", db)
        self.assertIn("doan_chamcong_ai_finetuned_test", launcher)
        self.assertNotIn("sqlcmd.exe", launcher.lower())
        self.assertIn("APP_DB_WRITES_ENABLED=1", env)
        self.assertIn("KIOSK_AUTO_PILOT_ENABLED=0", env)
        self.assertNotIn("KIOSK_ATTENDANCE_WRITES_ENABLED", env)
        self.assertIn("KIOSK_AUTO_PILOT_ENABLED", kiosk)
        self.assertIn("Database::assertFineTunedCloneConnection()", kiosk)
        self.assertNotIn("KIOSK_ATTENDANCE_WRITES_ENABLED", kiosk)

if __name__ == "__main__":
    unittest.main()
