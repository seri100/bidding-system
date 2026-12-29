import os
import tempfile
import unittest
from pathlib import Path
from attachment_duplicate_audit import audit

class TestDuplicateAudit(unittest.TestCase):
    def test_content_identity_and_hardlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a").mkdir()
            (d / "b").mkdir()
            (d / "a" / "notice.pdf").write_bytes(b"same")
            (d / "b" / "copy.pdf").write_bytes(b"same")
            (d / "b" / "notice.pdf").write_bytes(b"other")
            (d / "different.pdf").write_bytes(b"diff")
            os.link(d / "a" / "notice.pdf", d / "alias.pdf")
            report = audit(d, 100)
            self.assertEqual(report["status"], "complete")
            self.assertEqual(report["regular_files"], 5)
            self.assertEqual(report["logical_repeated_paths"], 2)
            self.assertEqual(report["logical_repeated_bytes"], 8)
            self.assertEqual(len(report["identical_content_groups"]), 1)
            self.assertEqual(report["identical_content_groups"][0]["distinct_reported_inodes"], 2)
            self.assertEqual(len(report["same_filename_different_sizes"]), 1)
            self.assertEqual((d / "b" / "notice.pdf").read_bytes(), b"other")
            self.assertIsNone(report["physical_bytes_reclaimable"])

    def test_budget_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a").write_bytes(b"same")
            (d / "b").write_bytes(b"same")
            (d / "link").symlink_to(d / "a")
            report = audit(d, 4)
            self.assertEqual(report["status"], "partial")
            self.assertEqual(report["unhashed_candidate_files"], 1)
            self.assertEqual(len(report["skipped_nonregular_files"]), 1)
            self.assertEqual(report["logical_repeated_paths"], 0)

if __name__ == "__main__":
    unittest.main()
