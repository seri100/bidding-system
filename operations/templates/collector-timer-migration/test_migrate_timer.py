"""Transaction tests use temporary files and a fake systemd/cron backend."""
import copy
from datetime import datetime, timezone
import hashlib
import tempfile
import unittest
from pathlib import Path
from migrate_timer import (
    plan_cron, restore_target, validate_config, read_units,
    transaction, audit_extra_cron, near_daily_boundary
)

TARGET = "0 1 * * * /example/runner # EXAMPLE"
MARKER = "# MIGRATED_EXAMPLE "
BEFORE = "# preserved comment\n" + TARGET + "\n7 2 * * * /example/other\n"
AFTER = plan_cron(BEFORE,TARGET,MARKER)
UNITS = {"example.service":b"new service","example.timer":b"new timer"}

class FakeOps:
    def __init__(self, fail=None, concurrent=False):
        self.cron=BEFORE
        self.units={"example.service":b"old service","example.timer":None}
        self.enabled=False
        self.active=False
        self.fail=fail
        self.concurrent=concurrent
        self.log=[]

    def snapshot(self, units):
        return {"units":copy.deepcopy(self.units),"enabled":self.enabled,"active":self.active}

    def read_cron(self): return self.cron
    def write_cron(self,text):
        self.log.append("write_cron")
        if self.fail=="cron":
            self.fail=None
            raise RuntimeError("test cron failure")
        self.cron=text

    def write_units(self,units):
        self.log.append("write_units")
        self.units=dict(units)
        if self.fail=="concurrent_before_cron":
            self.cron += "8 3 * * * /example/new-other\n"

    def reload(self): self.log.append("reload")
    def enable(self):
        self.log.append("enable")
        self.enabled=True;self.active=True
        if self.fail=="enable": raise RuntimeError("test activation failure")
        if self.concurrent: self.cron+="8 3 * * * /example/new-other\n"
    def verify(self,units,cron):
        self.log.append("verify")
        if self.fail=="verify" or self.cron!=cron:
            raise RuntimeError("test verification failure")
    def verify_preserved(self):
        if self.fail=="preserved": raise RuntimeError("test unrelated definition change")
    def quiesce(self):
        self.log.append("quiesce")
        if self.fail=="quiesce": raise RuntimeError("cannot stop")
        self.active=False;self.enabled=False
    def restore_units(self,snapshot):
        self.log.append("restore_units");self.units=copy.deepcopy(snapshot["units"])
    def restore_state(self,snapshot):
        self.log.append("restore_state");self.enabled=snapshot["enabled"];self.active=snapshot["active"]

class CronTests(unittest.TestCase):
    def test_only_exact_target_is_commented(self):
        self.assertEqual(AFTER,BEFORE.replace(TARGET,MARKER+TARGET))
        self.assertEqual(restore_target(AFTER,TARGET,MARKER),BEFORE)

    def test_idempotent_comment(self):
        self.assertEqual(plan_cron(AFTER,TARGET,MARKER),AFTER)

    def test_duplicate_target_rejected(self):
        with self.assertRaises(ValueError):
            plan_cron(BEFORE+TARGET+"\n",TARGET,MARKER)

    def test_unknown_target_rejected(self):
        with self.assertRaises(ValueError):
            plan_cron("7 2 * * * /example/other\n",TARGET,MARKER)

    def test_line_endings_and_unrelated_entries_preserved(self):
        original=BEFORE.replace("\n","\r\n")
        result=plan_cron(original,TARGET,MARKER)
        self.assertEqual(restore_target(result,TARGET,MARKER),original)

    def test_same_runner_different_schedule_rejected(self):
        cfg={"runner_path":"/example/runner","cron_target":TARGET}
        with self.assertRaises(ValueError):
            audit_extra_cron(cfg,BEFORE+"5 1 * * * /example/runner\n")

class TransactionTests(unittest.TestCase):
    def run_tx(self,ops):
        transaction(ops,UNITS,BEFORE,AFTER,TARGET,MARKER)

    def test_success_disables_cron_before_enabling_timer(self):
        ops=FakeOps();self.run_tx(ops)
        self.assertEqual(ops.cron,AFTER)
        self.assertTrue(ops.active and ops.enabled)
        self.assertLess(ops.log.index("write_cron"),ops.log.index("enable"))

    def test_activation_failure_restores_prior_state(self):
        ops=FakeOps(fail="enable")
        with self.assertRaises(RuntimeError):self.run_tx(ops)
        self.assertEqual(ops.cron,BEFORE)
        self.assertFalse(ops.active)
        self.assertEqual(ops.units,{"example.service":b"old service","example.timer":None})
        self.assertLess(ops.log.index("quiesce"),ops.log.index("restore_units"))

    def test_cron_install_failure_restores_units(self):
        ops=FakeOps(fail="cron")
        with self.assertRaises(RuntimeError):self.run_tx(ops)
        self.assertEqual(ops.cron,BEFORE)
        self.assertFalse(ops.enabled)

    def test_post_install_failure_rolls_back(self):
        for failure in ("verify","preserved"):
            with self.subTest(failure=failure):
                ops=FakeOps(fail=failure)
                with self.assertRaises(RuntimeError):self.run_tx(ops)
                self.assertEqual(ops.cron,BEFORE)
                self.assertFalse(ops.active)

    def test_concurrent_edit_before_write_is_preserved(self):
        ops=FakeOps(fail="concurrent_before_cron")
        with self.assertRaises(RuntimeError):self.run_tx(ops)
        self.assertIn("new-other",ops.cron)
        self.assertIn(TARGET,ops.cron)
        self.assertFalse(ops.active)

    def test_concurrent_edit_after_write_is_preserved_on_rollback(self):
        ops=FakeOps(concurrent=True)
        with self.assertRaises(RuntimeError):self.run_tx(ops)
        self.assertEqual(ops.cron,BEFORE+"8 3 * * * /example/new-other\n")
        self.assertFalse(ops.active)

    def test_prior_enabled_timer_state_is_restored(self):
        ops=FakeOps(fail="verify");ops.enabled=True;ops.active=True
        with self.assertRaises(RuntimeError):self.run_tx(ops)
        self.assertTrue(ops.active and ops.enabled)

class ConfigTests(unittest.TestCase):
    def fixture(self,folder,service=None):
        service=service or "[Unit]\nDescription=Example\n[Service]\nUser=example\nExecStart=/usr/bin/true\n"
        data={"example.service":service.encode(),"example.timer":b"[Timer]\nOnCalendar=*-*-* 01:00:00 UTC\nPersistent=false\nRandomizedDelaySec=0\n"}
        for name,body in data.items(): (Path(folder)/name).write_bytes(body)
        return {"user":"example","service":"example.service","timer":"example.timer",
            "source_dir":folder,"runner_lock":folder+"/lock","runner_path":"/example/runner",
            "cron_target":TARGET,"cron_marker":MARKER,"timezone":"UTC","daily_times":["01:00"],
            "unit_sha256":{n:hashlib.sha256(b).hexdigest() for n,b in data.items()},
            "preserve_timers":["other.timer"],"forbid_active_timers":[]}

    def test_reviewed_files_validate(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);validate_config(cfg)
            self.assertEqual(set(read_units(cfg)),set(cfg["unit_sha256"]))

    def test_changed_file_digest_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);(Path(folder)/"example.timer").write_text("changed")
            with self.assertRaises(ValueError):read_units(cfg)

    def test_unit_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);p=Path(folder)/"example.timer";p.rename(Path(folder)/"original")
            p.symlink_to(Path(folder)/"original")
            with self.assertRaises(ValueError):read_units(cfg)

    def test_root_account_and_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);cfg["user"]="root"
            with self.assertRaises(ValueError):validate_config(cfg)
            cfg=self.fixture(folder);cfg["timer"]="../other.timer"
            with self.assertRaises(ValueError):validate_config(cfg)

    def test_privileged_exec_prefix_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder,"[Service]\nUser=example\nExecStart=-+/usr/bin/true\n")
            with self.assertRaises(ValueError):read_units(cfg)


    def test_calendar_change_rejected_even_with_updated_digest(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);p=Path(folder)/"example.timer"
            p.write_text("[Timer]\nOnCalendar=*-*-* 02:00:00 UTC\nPersistent=false\nRandomizedDelaySec=0\n")
            cfg["unit_sha256"]["example.timer"]=hashlib.sha256(p.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):read_units(cfg)

    def test_catchup_run_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=self.fixture(folder);p=Path(folder)/"example.timer"
            p.write_bytes(p.read_bytes().replace(b"Persistent=false",b"Persistent=true"))
            cfg["unit_sha256"]["example.timer"]=hashlib.sha256(p.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):read_units(cfg)

    def test_migration_avoids_before_and_after_scheduled_boundary(self):
        for minute,second in ((59,30),(0,20)):
            hour=0 if minute==59 else 1
            self.assertTrue(near_daily_boundary(datetime(2026,1,1,hour,minute,second,tzinfo=timezone.utc),["01:00"]))
        self.assertFalse(near_daily_boundary(datetime(2026,1,1,3,0,tzinfo=timezone.utc),["01:00"]))

if __name__=="__main__":unittest.main(verbosity=2)
