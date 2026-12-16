import hashlib
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.verify_colab_bundles import inspect_archive, safe_archive_path


def make_archive(path, files, *, corrupt_hash=False):
    entries = []
    for name, content in files.items():
        entries.append({"path": name, "bytes": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()})
    if corrupt_hash and entries:
        entries[0]["sha256"] = "0" * 64
    manifest_name = "CODE_BUNDLE_MANIFEST.json"
    manifest = {"bundle_type": "code", "files": entries}
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr(manifest_name, json.dumps(manifest))


class BundleVerifierTests(unittest.TestCase):
    def test_safe_path_accepts_nested_posix_path(self):
        self.assertEqual(safe_archive_path("src/model/iresnet.py").as_posix(), "src/model/iresnet.py")

    def test_safe_path_rejects_traversal_and_windows_forms(self):
        for value in ("../outside", "/absolute", "C:/outside", "src\\file.py", "x/../y"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                safe_archive_path(value)

    def test_hash_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.zip"
            make_archive(path, {"src/a.py": b"real"}, corrupt_hash=True)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                inspect_archive(path, expected_type="code", check_project_requirements=False)

    def test_valid_small_manifest_archive_passes_integrity_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "valid.zip"
            make_archive(path, {"src/a.py": b"real"})
            result = inspect_archive(path, expected_type="code", check_project_requirements=False)
            self.assertEqual(result["state"], "BUNDLE_VERIFIED")
            self.assertEqual(result["zip_crc"], "PASS")

    def test_symlink_member_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "link.zip"
            info = zipfile.ZipInfo("src/link")
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(info, b"target")
            with self.assertRaisesRegex(ValueError, "symlink"):
                inspect_archive(path, check_project_requirements=False)


if __name__ == "__main__":
    unittest.main()
