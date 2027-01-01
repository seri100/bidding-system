"""Offline no-network tests; fixtures are not real credentials or drive IDs."""
import argparse
import contextlib
import datetime as dt
import io
import json
import os
from pathlib import Path
import pwd
import socket
import tempfile
import unittest
from unittest.mock import patch

import status_bridge as bridge


class TestStatusBridge(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.config = self.base / "rclone.conf"
        self.payload = b'{"test":true}\n'
        self.dest = self.base / "status.json"
        self.dest.write_bytes(self.payload)
        self.write_config()
        self.args = argparse.Namespace(
            role="B", remote=bridge.REMOTE, config=str(self.config),
            expected_hostname=socket.gethostname(),
            expected_user=pwd.getpwuid(os.geteuid()).pw_name,
            approved_drive_id="fixture-drive", approved_app_root_id="fixture-root",
            approved_client_id="fixture-client",
        )
        self.calls = []

    def write_config(self, **updates):
        fields = dict(type="onedrive", access_scopes="Files.ReadWrite.AppFolder offline_access",
                      drive_id="fixture-drive", root_folder_id="fixture-root",
                      drive_type="personal", token="fixture", client_id="fixture-client")
        fields.update(updates)
        self.config.write_text(f"[{bridge.REMOTE}]\n" +
                               "\n".join(f"{k}={v}" for k,v in fields.items())+"\n")
        self.config.chmod(0o600)

    def approved(self):
        return bridge.config_ok(str(self.config), "fixture-drive", "fixture-root", "fixture-client")

    def mock_publish(self, *, backend="onedrive", upload_rc=0, read_rc=0, read=None):
        def fake(args, timeout=15, env=None):
            self.calls.append(args)
            if "listremotes" in args:
                return 0, (f"{bridge.REMOTE}: {backend}\n").encode()
            if "copyto" in args:
                return upload_rc, b""
            if "cat" in args:
                return read_rc, self.payload if read is None else read
            raise AssertionError("unexpected command")
        with patch.object(bridge, "BASE", self.base), patch.object(bridge,"run_bytes", fake), \
                contextlib.redirect_stdout(io.StringIO()):
            result = bridge.publish(self.args,self.dest,self.payload,"fixture-run")
        receipt = json.loads((self.base/"publication.json").read_text())
        return result, receipt["state"]

    def test_minimal_config(self):
        self.assertTrue(self.approved())

    def test_default_broad_scopes_blocked(self):
        self.write_config(access_scopes="Files.Read Files.ReadWrite Files.Read.All Files.ReadWrite.All Sites.Read.All offline_access")
        self.assertFalse(self.approved())
        self.assertEqual(self.mock_publish(), (3,"blocked"))
        self.assertEqual(self.calls, [])

    def test_scope_missing(self):
        self.write_config(access_scopes="")
        self.assertFalse(self.approved())

    def test_root_mismatch(self):
        self.write_config(root_folder_id="wrong")
        self.assertFalse(self.approved())

    def test_drive_mismatch(self):
        self.write_config(drive_id="wrong")
        self.assertFalse(self.approved())

    def test_client_mismatch(self):
        self.write_config(client_id="wrong")
        self.assertFalse(self.approved())

    def test_wrong_type(self):
        self.write_config(type="drive")
        self.assertFalse(self.approved())

    def test_world_readable(self):
        self.config.chmod(0o644)
        self.assertFalse(self.approved())

    def test_shared_config(self):
        with self.config.open("a") as f:
            f.write("\n[other]\ntype=drive\n")
        self.assertFalse(self.approved())

    def test_missing_config(self):
        self.config.unlink()
        self.assertFalse(self.approved())

    def test_host_mismatch(self):
        self.args.expected_hostname="wrong"
        self.assertEqual(self.mock_publish(),(3,"blocked"))
        self.assertEqual(self.calls,[])

    def test_user_mismatch(self):
        self.args.expected_user="wrong"
        self.assertEqual(self.mock_publish(),(3,"blocked"))
        self.assertEqual(self.calls,[])

    def test_remote_mismatch(self):
        self.args.remote="bid-status"
        self.assertEqual(self.mock_publish(),(3,"blocked"))
        self.assertEqual(self.calls,[])

    def test_backend_mismatch(self):
        self.assertEqual(self.mock_publish(backend="drive"), (3,"blocked"))
        self.assertEqual(len(self.calls),1)

    def test_upload_failed(self):
        self.assertEqual(self.mock_publish(upload_rc=1),(1,"upload_unverified"))
        self.assertEqual(len(self.calls),2)

    def test_readback_failed(self):
        self.assertEqual(self.mock_publish(read_rc=1),(2,"readback_unverified"))

    def test_trailing_whitespace_mismatch(self):
        self.assertEqual(self.mock_publish(read=self.payload.rstrip()),(2,"readback_unverified"))

    def test_success_role_b(self):
        self.assertEqual(self.mock_publish(),(0,"upload_readback_ok"))
        expected = "bid-status-onedrive:BidServerStatus-B/status.json"
        self.assertTrue(all(expected in c for c in self.calls[1:]))
        self.assertTrue(all(str(self.config) in c for c in self.calls))

    def test_success_role_a(self):
        self.args.role="A"
        self.assertEqual(self.mock_publish(),(0,"upload_readback_ok"))
        self.assertTrue(all("bid-status-onedrive:BidServerStatus-A/status.json" in c for c in self.calls[1:]))

    def test_no_environment_overrides(self):
        with patch.dict(os.environ,{"RCLONE_CONFIG_BID_STATUS_ONEDRIVE_TYPE":"drive","RCLONE_ONEDRIVE_ACCESS_SCOPES":"Files.ReadWrite.All"}):
            env=bridge.rclone_env()
        self.assertFalse(any(k.upper().startswith("RCLONE_") for k in env))

    def test_file_atomic_bytes(self):
        dest=self.base/"atomic.json"
        bridge.atomic_bytes(dest,b"123")
        self.assertEqual(dest.read_bytes(),b"123")
        self.assertEqual(dest.stat().st_mode & 0o077,0)

    def test_collect_budget(self):
        def fake(args, timeout=15, env=None):
            raise AssertionError("deadline should avoid calls")
        with patch.object(bridge,"run",fake),patch.object(bridge.time,"monotonic",side_effect=[0,121,121]):
            self.assertEqual(bridge.collect_units("B"),{"observed":False,"units":{}})

    def unit_fixture(self, *, file_units="", loaded_units="", targets=None,
                     file_rc=0, loaded_rc=0, failed=None, role="B", states=None):
        targets = targets or {}
        failed = failed or set()
        calls = []
        def fake(args, timeout=15, env=None):
            calls.append(args)
            if "list-unit-files" in args:
                return file_rc, file_units
            if "list-units" in args:
                return loaded_rc, loaded_units
            if args[1] == "show":
                unit = args[2]
                if "--property=Unit" in args:
                    return (0,targets[unit]) if unit in targets else (1,"")
                if unit in failed:
                    return 1,""
                return 0,(states or {}).get(unit,"LoadState=loaded\nActiveState=active\nSubState=running")
            raise AssertionError("unexpected query")
        with patch.object(bridge,"run",fake):
            result=bridge.collect_units(role)
        return result,calls

    def test_template_not_observed_but_timer_instance_is(self):
        result,calls=self.unit_fixture(
            file_units="bid-b-readonly@.service static\nbid-b-readonly-example.timer enabled",
            targets={"bid-b-readonly-example.timer":"bid-b-readonly@example.service"})
        self.assertTrue(result["observed"])
        self.assertEqual(set(result["units"]),{"bid-b-readonly-example.timer","bid-b-readonly@example.service"})
        self.assertFalse(any("bid-b-readonly@.service" in c for c in calls))

    def test_loaded_instance_and_file_duplicate_once(self):
        result,calls=self.unit_fixture(
            file_units="ssh.service enabled\nbid-b-nosend@.service static",
            loaded_units="ssh.service loaded active running\n● bid-b-nosend@example.service loaded failed failed")
        self.assertTrue(result["observed"])
        self.assertEqual(set(result["units"]),{"ssh.service","bid-b-nosend@example.service"})
        self.assertEqual(sum(c[:3]==["systemctl","show","ssh.service"] for c in calls),1)

    def test_timer_target_query_failure_partial(self):
        result,_=self.unit_fixture(file_units="bid-b-example.timer enabled")
        self.assertFalse(result["observed"])
        self.assertIn("bid-b-example.timer",result["units"])

    def test_unapproved_timer_target_not_observed(self):
        result,calls=self.unit_fixture(file_units="bid-b-example.timer enabled",
            targets={"bid-b-example.timer":"unrelated-private.service"})
        self.assertFalse(result["observed"])
        self.assertNotIn("unrelated-private.service",result["units"])
        self.assertFalse(any("unrelated-private.service" in c for c in calls))

    def test_missing_runtime_inventory_partial(self):
        result,_=self.unit_fixture(file_units="ssh.service enabled",loaded_rc=1)
        self.assertFalse(result["observed"])
        self.assertIn("ssh.service",result["units"])

    def test_failed_real_unit_not_hidden(self):
        result,_=self.unit_fixture(file_units="bid-nr-example.service static",
            failed={"bid-nr-example.service"},role="A")
        self.assertFalse(result["observed"])
        self.assertEqual(result["units"],{"bid-nr-example.service":{"observed":False}})

    def test_target_already_listed_once(self):
        result,calls=self.unit_fixture(file_units="bid-b-example.timer enabled\nbid-b-example.service enabled",
            loaded_units="bid-b-example.service loaded inactive dead",
            targets={"bid-b-example.timer":"bid-b-example.service"})
        self.assertTrue(result["observed"])
        self.assertEqual(sum(c[:3]==["systemctl","show","bid-b-example.service"] for c in calls),1)

    def test_invalid_target_and_template_target_rejected(self):
        for target in ("bid-b-example@.service","bid-b-example.service\nbid-b-other.service"):
            result,calls=self.unit_fixture(file_units="bid-b-example.timer enabled",
                targets={"bid-b-example.timer":target})
            self.assertFalse(result["observed"])
            self.assertEqual(set(result["units"]),{"bid-b-example.timer"})

    def test_activating_start_substate(self):
        result,_=self.unit_fixture(file_units="bid-nr-example.service static",role="A",
            states={"bid-nr-example.service":"LoadState=loaded\nActiveState=activating\nSubState=start"})
        self.assertTrue(result["observed"])
        self.assertEqual(result["units"]["bid-nr-example.service"]["SubState"],"start")

    def test_start_not_valid_loadstate(self):
        result,_=self.unit_fixture(file_units="bid-nr-example.service static",role="A",
            states={"bid-nr-example.service":"LoadState=start\nActiveState=activating\nSubState=start"})
        self.assertFalse(result["observed"])
        self.assertEqual(result["units"]["bid-nr-example.service"]["LoadState"],"unknown")

    def test_local_snapshot_schema(self):
        with patch.object(bridge,"collect_units",return_value={"observed":True,"units":{}}),patch.object(bridge,"notice",return_value={"status":"unobserved"}):
            data=bridge.collect("B")
        self.assertEqual(data["schema"],1)
        self.assertEqual(data["role"],"B")
        self.assertEqual(set(data),{"schema","role","observed_at","uptime_seconds","root_disk_used_pct","root_disk_free_mib","services","g2b_notice","scope"})

if __name__=="__main__":
    unittest.main()
