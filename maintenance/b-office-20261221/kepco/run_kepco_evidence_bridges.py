#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run KEPCO evidence bridges sequentially and persist PASS/HOLD separately.

A zero scheduler exit means the dispatcher itself completed. It never means the
migration integrity gate passed; production_ready remains false.
"""
from __future__ import print_function
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import subprocess
import time

BASE = Path("/home/pi/bid_elec")
STAGE = BASE / "migration-staging"
LOGS = BASE / "logs"
LOCAL_STATE = BASE / "state" / "kepco_evidence_bridges_state.json"
NAS_STATE = Path("/mnt/vol1/remote_B/logs/KEPCO_EVIDENCE_BRIDGES_STATE.json")
TIMEOUT_SECONDS = 45

JOBS = [
    ("core_shadow", "/tmp/bid-kepco-b-core-shadow.lock", "kepco_core_shadow_review.py", [], "kepco_b_core_shadow.log"),
    ("legacy_review", "/tmp/bid-kepco-legacy-input-review.lock", "kepco_legacy_input_review_v1.py", [], "kepco_legacy_input_review.log"),
    ("owned_calendar", "/tmp/bid-kepco-owned-calendar.lock", "kepco_runtime_bridge_v1.py", ["--apply-calendar"], "kepco_owned_calendar.log"),
    ("shared_compat", "/tmp/bid-kepco-shared-compat.lock", "kepco_sync_shared_state_v1.py", ["--apply"], "kepco_shared_compat.log"),
    ("cancel_input", "/tmp/bid-kepco-cancel-input.lock", "kepco_cancel_input_bridge_v1.py", ["--apply"], "kepco_cancel_input.log"),
]


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + ".tmp-" + str(os.getpid()))
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(temp), str(path))


def run_job(name, lock_path, script, args, log_name):
    started = time.time()
    command = ["/usr/bin/flock", "-n", lock_path, "/usr/bin/python3", str(STAGE / script)] + args
    status = "HOLD"
    returncode = None
    output = ""
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=TIMEOUT_SECONDS,
        )
        returncode = completed.returncode
        output = completed.stdout or ""
        status = "PASS" if returncode == 0 else "HOLD"
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        output = (exc.stdout or "") + "\nTIMEOUT after %ds" % TIMEOUT_SECONDS
        status = "HOLD_TIMEOUT"
    checked_at = datetime.now(timezone.utc).isoformat()
    with (LOGS / log_name).open("a", encoding="utf-8") as handle:
        handle.write("\n[%s] [BRIDGE_DISPATCH] name=%s status=%s rc=%s\n" % (checked_at, name, status, returncode))
        if output:
            handle.write(output)
            if not output.endswith("\n"):
                handle.write("\n")
    return {
        "name": name,
        "status": status,
        "returncode": returncode,
        "duration_seconds": round(time.time() - started, 3),
    }


def main():
    generated_at = datetime.now(timezone.utc).isoformat()
    if not os.path.ismount("/mnt/vol1"):
        state = {
            "schema": "KEPCO_EVIDENCE_BRIDGES_STATE_V1",
            "generated_at": generated_at,
            "scheduler_completed": False,
            "overall": "INFRASTRUCTURE_FAILURE",
            "reason": "NAS_NOT_MOUNTED",
            "production_ready": False,
            "steps": [],
        }
        atomic_json(LOCAL_STATE, state)
        return 1
    steps = [run_job(*job) for job in JOBS]
    overall = "PASS" if all(step["status"] == "PASS" for step in steps) else "INTEGRITY_HOLD"
    state = {
        "schema": "KEPCO_EVIDENCE_BRIDGES_STATE_V1",
        "generated_at": generated_at,
        "scheduler_completed": True,
        "overall": overall,
        "production_ready": False,
        "steps": steps,
    }
    atomic_json(LOCAL_STATE, state)
    atomic_json(NAS_STATE, state)
    print(json.dumps({"overall": overall, "steps": steps, "production_ready": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
