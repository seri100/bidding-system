import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
from ssh_recovery_probe import assess, probe, ssh_args, classify_error

BOOT = "12345678-1234-1234-1234-123456789abc"
def fixture():
    return {"hostname": "fixture", "boot_id": BOOT, "units": {
        "a.service": {"status": 0, "LoadState": "loaded", "ActiveState": "active", "UnitFileState": "enabled"},
        "collect.service": {"status": 0, "LoadState": "loaded", "ActiveState": "inactive"},
        "collect.timer": {"status": 0, "LoadState": "loaded", "ActiveState": "active", "UnitFileState": "enabled",
                          "SubState": "waiting", "Triggers": "collect.service",
                          "NextElapseUSecRealtime": "Tue 2026-12-29 12:00:00 KST", "NextElapseUSecMonotonic": "0"},
    }}

class ProbeTest(unittest.TestCase):
    def test_strict_arguments(self):
        args = ssh_args("user@fixture", Path("key"), Path("known_hosts"))
        for expected in ("BatchMode=yes", "StrictHostKeyChecking=yes", "IdentitiesOnly=yes", "ControlMaster=no"):
            self.assertIn(expected, args)
        self.assertNotIn("-F", args)
        self.assertIn("UserKnownHostsFile=known_hosts", args)
    @patch("ssh_recovery_probe.subprocess.run")
    def test_local_config_denied_no_retry(self, run):
        run.return_value = SimpleNamespace(returncode=255, stderr="Bad owner or permissions on config")
        out = probe("user@fixture","fixture",Path("key"),None,[],{})
        self.assertEqual(out["reason"],"LOCAL_SSH_CONFIG_INVALID")
        self.assertEqual(run.call_count,1)
    def test_fit_and_boot_change(self):
        r=assess(fixture(),"fixture",["a.service"],{"collect.timer":"collect.service"},
                 "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        self.assertEqual(r["check_status"],"PASS")
        self.assertEqual(r["nas_sync_recovery"],"UNVERIFIED")
        self.assertEqual(r["scheduled_execution_recovery"],"UNVERIFIED")
    def test_wrong_identity_and_unchanged_boot(self):
        r=assess(fixture(),"other",[],{},BOOT)
        self.assertFalse(r["checks"]["expected_host"])
        self.assertFalse(r["checks"]["boot_id_changed"])
        self.assertEqual(r["check_status"],"HOLD")
    def test_missing_next_and_wrong_trigger(self):
        f=fixture()
        f["units"]["collect.timer"]["NextElapseUSecRealtime"]="n/a"
        self.assertEqual(assess(f,"fixture",[],{"collect.timer":"collect.service"})["check_status"],"HOLD")
        f["units"]["collect.timer"]["SubState"]="running"
        f["units"]["collect.service"]["ActiveState"]="activating"
        self.assertEqual(assess(f,"fixture",[],{"collect.timer":"collect.service"})["check_status"],"PASS")
        f["units"]["collect.timer"]["Triggers"]="wrong.service"
        self.assertEqual(assess(f,"fixture",[],{"collect.timer":"collect.service"})["check_status"],"HOLD")
    def test_disabled_service_holds(self):
        f=fixture()
        f["units"]["a.service"]["UnitFileState"]="disabled"
        self.assertEqual(assess(f,"fixture",["a.service"],{})["check_status"],"HOLD")
    def test_auth_host_key_and_dns(self):
        self.assertEqual(classify_error("Permission denied (publickey)"),"AUTHENTICATION_FAILED")
        self.assertEqual(classify_error("Host key verification failed."),"HOST_KEY_NOT_VERIFIED")
        self.assertEqual(classify_error("Could not resolve hostname fixture"),"HOST_RESOLUTION_FAILED")

if __name__=="__main__":
    unittest.main()
