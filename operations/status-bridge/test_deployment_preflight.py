import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import deployment_preflight as p


class PreflightTests(unittest.TestCase):
    def test_private_config_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "rclone.conf"
            x.write_text("[unrelated-private-name]\ntype = drive\ntoken = SECRET1\n"
                         "[bid-status-onedrive]\ntype = onedrive\n"
                         "access_scopes = offline_access Files.ReadWrite.AppFolder\n"
                         "drive_type = personal\n"
                         "token = SECRET2\nclient_id = PRIVATE_ID\n")
            x.chmod(0o600)
            result = p.config_summary(x)
            self.assertEqual(result["state"], "parsed_local_declarations")
            self.assertTrue(result["parent_private"])
            self.assertEqual(result["onedrive_remote_count"], 1)
            self.assertTrue(result["dedicated_declared_app_scopes"])
            self.assertTrue(result["dedicated_personal_drive"])
            self.assertIsNone(result["dedicated_app_folder_declared"])
            self.assertFalse(result["dedicated_root_folder_override_present"])
            text = json.dumps(result)
            for s in ("SECRET", "PRIVATE_ID", "unrelated-private-name", tmp):
                self.assertNotIn(s, text)

    def test_broad_declared_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "rclone.conf"
            x.write_text("[bid-status-onedrive]\ntype=onedrive\n"
                         "access_scopes=Files.ReadWrite.All offline_access\n")
            x.chmod(0o600)
            self.assertFalse(p.config_summary(x)["dedicated_declared_app_scopes"])

    def test_absent_and_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "x"
            self.assertEqual(p.config_summary(x)["state"], "absent")
            x.write_text("secret")
            x.chmod(0o644)
            self.assertEqual(p.config_summary(x)["state"], "not_private_regular_owned")
            y = Path(tmp) / "y"
            y.symlink_to(x)
            self.assertEqual(p.config_summary(y)["state"], "not_private_regular_owned")

    def test_bad_config_not_echoed(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "x"
            x.write_text("SECRET CONFIG DATA")
            x.chmod(0o600)
            result = p.config_summary(x)
            self.assertEqual(result["state"], "unreadable_or_non_ini")
            self.assertNotIn("SECRET", json.dumps(result))

    def test_overlarge(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "x"
            x.write_bytes(b"x" * (p.MAX_CONFIG + 1))
            x.chmod(0o600)
            self.assertEqual(p.config_summary(x)["state"], "too_large")

    def test_list_and_show_system_and_user(self):
        seen = []
        def runner(args, deadline):
            seen.append(args)
            if "list-unit-files" in args:
                return 0, "bid-test.timer enabled\nbid-test.service static\nother.timer enabled\n"
            return 0, ("Id=bid-test.timer\nLoadState=loaded\nActiveState=active\n"
                       "Triggers=bid-test.service\nNextElapseUSecRealtime=Fri 2027-01-01 01:30:00 KST\n"
                       "Environment=SECRET\n\nId=bid-test.service\nResult=success\n"
                       "ExecMainStatus=0\nExecStart=SECRET\n")
        for user in (False, True):
            result = p.manager_summary(100, user, runner)
            self.assertEqual(result["state"], "observed")
            self.assertEqual(result["other_timer_count"], 1)
            self.assertEqual(result["units"]["bid-test.service"]["ExecMainStatus"], "0")
            self.assertNotIn("SECRET", json.dumps(result))
        self.assertTrue(all("--user" in cmd for cmd in seen[-2:]))
        self.assertTrue(all("--user" not in cmd for cmd in seen[:2]))

    def test_user_bus_unavailable(self):
        self.assertEqual(p.manager_summary(100, True, lambda *_: (1, "SECRET"))["state"],
                         "unobserved")

    def test_partial_show(self):
        def runner(args, deadline):
            if "list-unit-files" in args:
                return 0, "bid-test.service enabled\nbid-test.timer enabled\n"
            return 0, "Id=bid-test.service\nLoadState=loaded\n"
        self.assertEqual(p.manager_summary(100, False, runner)["state"], "partial")

    def test_over_limit_no_show(self):
        def runner(args, deadline):
            self.assertIn("list-unit-files", args)
            return 0, "\n".join(f"bid-{i}.timer enabled" for i in range(p.LIMIT + 1))
        self.assertEqual(p.manager_summary(100, False, runner)["state"], "over_limit")

    def test_rclone_help_local_only(self):
        def runner(args, deadline):
            self.assertEqual(args[:3], ["rclone", "--config", "/dev/null"])
            if "version" in args:
                return 0, "rclone v1.60.1-DEV\nSECRET"
            return 0, "  --onedrive-access-scopes string\n#### --onedrive-root-folder-id\nSECRET"
        with tempfile.TemporaryDirectory() as tmp, patch.object(p.shutil, "which", return_value="/bin/rclone"):
            result = p.rclone_summary(100, Path(tmp), runner)
            self.assertTrue(result["help_access_scopes"])
            self.assertTrue(result["help_root_folder_id"])
            self.assertFalse(result["help_app_folder"])
            self.assertEqual(result["actual_oauth_scopes"], "UNVERIFIED")
            self.assertNotIn("SECRET", json.dumps(result))

    def test_app_folder_feature_detection_exact_and_unobserved(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                p.shutil, "which", return_value="/bin/rclone"):
            cases = [(0, "#### --onedrive-app-folder\n", True),
                     (0, "--onedrive-app-folder bool\n", True),
                     (0, "#### --onedrive-app-folder-extra\n", False),
                     (0, "Text mentions --onedrive-app-folder\n", False),
                     (1, "--onedrive-app-folder\nSECRET", None),
                     (None, "", None)]
            for rc, body, expected in cases:
                with self.subTest(rc=rc, body=body):
                    def runner(args, deadline):
                        if "version" in args:
                            return 0, "rclone v1.60.1-DEV"
                        return rc, body
                    result = p.rclone_summary(100, Path(tmp), runner)
                    self.assertIs(result["help_app_folder"], expected)
                    self.assertEqual(result["actual_oauth_scopes"], "UNVERIFIED")
                    self.assertNotIn("SECRET", json.dumps(result))

    def test_app_folder_config_declaration_and_root_override_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "rclone.conf"
            for mode, declared, root in (
                    ("true", True, "PRIVATE_ROOT"),
                    ("false", False, ""),
                    ("invalid", None, "")):
                with self.subTest(mode=mode):
                    x.write_text("[bid-status-onedrive]\ntype=onedrive\n"
                                 f"app_folder={mode}\nroot_folder_id={root}\n"
                                 "token=PRIVATE_TOKEN\n")
                    x.chmod(0o600)
                    result = p.config_summary(x)
                    self.assertIs(result["dedicated_app_folder_declared"], declared)
                    self.assertIs(result["dedicated_root_folder_override_present"], bool(root))
                    self.assertFalse(result["dedicated_declared_app_scopes"])
                    self.assertNotIn("PRIVATE", json.dumps(result))

    def test_app_folder_wrong_backend_does_not_claim_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = Path(tmp) / "rclone.conf"
            x.write_text("[bid-status-onedrive]\ntype=drive\napp_folder=true\n"
                         "root_folder_id=PRIVATE_ROOT\n")
            x.chmod(0o600)
            result = p.config_summary(x)
            self.assertIsNone(result["dedicated_app_folder_declared"])
            self.assertIsNone(result["dedicated_root_folder_override_present"])

    def test_wrong_identity_no_inventory(self):
        with patch.object(p.socket, "gethostname", return_value="actual-host"), \
             patch.object(p, "manager_summary", side_effect=AssertionError), \
             patch.object(p, "rclone_summary", side_effect=AssertionError):
            result = p.inspect("different-host", "user")
            self.assertEqual(result["state"], "HOLD_IDENTITY_MISMATCH")
            self.assertFalse(result["identity_match"])
            self.assertEqual(result["oauth"], "UNVERIFIED")

    def test_deadline_no_subprocess(self):
        with patch.object(p.time, "monotonic", return_value=10), \
             patch.object(p.subprocess, "run", side_effect=AssertionError):
            self.assertEqual(p.safe_run(["not-run"], 9), (None, ""))

if __name__ == "__main__":
    unittest.main()
