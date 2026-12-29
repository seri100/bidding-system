#!/usr/bin/env python3
"""One-shot, read-only OpenSSH recovery acceptance probe. No scheduler or repair."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BOOT_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
UNIT_RE = re.compile(r"[a-zA-Z0-9_.:@-]+\.(service|timer)")
HOST_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*(?:@[a-zA-Z0-9][a-zA-Z0-9_.-]*)?")
REMOTE = r'''
import json, pathlib, subprocess, socket, sys
from datetime import datetime, timezone
units = UNITS
out = {"observed_at_utc": datetime.now(timezone.utc).isoformat(),
       "hostname": socket.gethostname(), "units": {}}
try:
    out["boot_id"] = pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
except OSError:
    out["boot_id"] = None
for unit in units:
    try:
        cmd = ["systemctl", "show", "--no-pager",
               "-p", "LoadState", "-p", "ActiveState", "-p", "SubState",
               "-p", "UnitFileState", "-p", "Result",
               "-p", "NextElapseUSecRealtime", "-p", "NextElapseUSecMonotonic",
               "-p", "Triggers", "-p", "NRestarts", "--", unit]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        fields = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
        out["units"][unit] = {"status": r.returncode, **fields}
    except (OSError, subprocess.TimeoutExpired):
        out["units"][unit] = {"status": None}
print(json.dumps(out))
'''

def ssh_args(target, identity, known_hosts=None):
    opts = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "IdentitiesOnly=yes", "-o", "PasswordAuthentication=no",
            "-o", "KbdInteractiveAuthentication=no", "-o", "ConnectTimeout=8",
            "-o", "ConnectionAttempts=1", "-o", "ControlMaster=no",
            "-o", "ControlPath=none", "-o", "ClearAllForwardings=yes",
            "-o", "ForwardAgent=no", "-o", "RequestTTY=no", "-o", "UpdateHostKeys=no",
            "-o", "VerifyHostKeyDNS=no", "-i", str(identity)]
    if known_hosts is not None:
        opts += ["-o", "UserKnownHostsFile=" + str(known_hosts)]
    return opts + [target]

def classify_error(stderr):
    err = stderr.lower()
    if "bad owner or permissions" in err or "bad configuration option" in err:
        return "LOCAL_SSH_CONFIG_INVALID"
    if "could not resolve hostname" in err or "name or service not known" in err:
        return "HOST_RESOLUTION_FAILED"
    if "host key verification failed" in err or "remote host identification has changed" in err:
        return "HOST_KEY_NOT_VERIFIED"
    if "permission denied" in err:
        return "AUTHENTICATION_FAILED"
    if "timed out" in err or "connection refused" in err or "no route to host" in err:
        return "TRANSPORT_FAILED"
    return "SSH_COMMAND_FAILED"

def nonempty_next(value):
    return isinstance(value, str) and value.strip().lower() not in ("", "0", "n/a", "infinity", "unset")

def assess(payload, expected_host, active_services, timers, previous_boot_id=None):
    checks = {}
    if payload.get("hostname") != expected_host:
        checks["expected_host"] = False
    else:
        checks["expected_host"] = True
    boot = payload.get("boot_id")
    checks["boot_id_readable"] = isinstance(boot, str) and bool(BOOT_RE.fullmatch(boot))
    if previous_boot_id is not None:
        checks["boot_id_changed"] = bool(checks["boot_id_readable"] and boot.lower() != previous_boot_id.lower())
    units = payload.get("units", {})
    if not isinstance(units, dict):
        units = {}
    def unit_info(name):
        u = units.get(name, {})
        return u if isinstance(u, dict) else {}
    for unit in active_services:
        u = unit_info(unit)
        checks[unit] = (u.get("status") == 0 and u.get("LoadState") == "loaded" and
                        u.get("ActiveState") == "active" and u.get("UnitFileState") == "enabled")
    for timer, trigger in timers.items():
        t = unit_info(timer)
        s = unit_info(trigger)
        # A running triggered service can legitimately have no next activation time.
        has_next = (nonempty_next(t.get("NextElapseUSecRealtime")) or
                    nonempty_next(t.get("NextElapseUSecMonotonic")))
        running = t.get("SubState") == "running" and s.get("ActiveState") in ("active", "activating")
        checks[timer] = (t.get("status") == 0 and s.get("status") == 0
                         and t.get("LoadState") == "loaded" and s.get("LoadState") == "loaded"
                         and t.get("ActiveState") == "active" and t.get("UnitFileState") == "enabled"
                         and str(t.get("Triggers", "")).split() == [trigger]
                         and (has_next or running))
    # A passing snapshot is not proof of an actual subsequent scheduled execution or NAS sync.
    return {"check_status": "PASS" if all(checks.values()) else "HOLD",
            "scope": "strict_ssh_and_explicit_unit_snapshot", "checks": checks, "evidence": payload,
            "scheduled_execution_recovery": "UNVERIFIED", "nas_sync_recovery": "UNVERIFIED"}

def probe(target, expected_host, identity, known_hosts, active_services, timers, previous_boot_id=None):
    argv = ssh_args(target, identity, known_hosts)
    try:
        pre = subprocess.run(argv[:1] + ["-G"] + argv[1:], text=True,
                             capture_output=True, timeout=10)
        if pre.returncode:
            return {"check_status": "HOLD", "stage": "local_ssh_config",
                    "reason": classify_error(pre.stderr)}
        all_units = sorted(set(active_services) | set(timers) | set(timers.values()))
        payload = REMOTE.replace("units = UNITS", "units = " + repr(all_units), 1)
        r = subprocess.run(argv + ["python3 -"], input=payload, text=True,
                           capture_output=True, timeout=min(180, 18 + 9 * len(all_units)))
        if r.returncode:
            return {"check_status": "HOLD", "stage": "strict_ssh_probe",
                    "reason": classify_error(r.stderr)}
        try:
            data = json.loads(r.stdout)
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, TypeError):
            return {"check_status": "HOLD", "stage": "remote_evidence",
                    "reason": "INVALID_JSON"}
        return assess(data, expected_host, active_services, timers, previous_boot_id)
    except subprocess.TimeoutExpired:
        return {"check_status": "HOLD", "stage": "probe", "reason": "TIMEOUT"}
    except OSError:
        return {"check_status": "HOLD", "stage": "probe", "reason": "SSH_UNAVAILABLE"}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", required=True, help="existing approved user@host or SSH alias")
    p.add_argument("--expected-host", required=True, help="exact hostname from prior authorized evidence")
    p.add_argument("--identity", required=True, type=Path, help="existing authorized private key path")
    p.add_argument("--known-hosts", type=Path, help="existing trusted host-key file, if not default")
    p.add_argument("--active-service", action="append", default=[], help="enabled, continuously active service")
    p.add_argument("--timer", action="append", default=[], metavar="TIMER=SERVICE",
                   help="enabled timer and its exact previously verified trigger service")
    p.add_argument("--previous-boot-id", help="optional pre-reboot UUID for comparison only")
    a = p.parse_args()
    if not HOST_RE.fullmatch(a.target) or not HOST_RE.fullmatch(a.expected_host) or "@" in a.expected_host:
        p.error("invalid host or target")
    if not a.identity.is_file() or (a.known_hosts is not None and not a.known_hosts.is_file()):
        p.error("use only existing authorized identity and host-key files")
    if a.previous_boot_id and not BOOT_RE.fullmatch(a.previous_boot_id):
        p.error("invalid previous boot ID")
    if any(not UNIT_RE.fullmatch(u) or not u.endswith(".service") for u in a.active_service):
        p.error("invalid service name")
    timers = {}
    for pair in a.timer:
        t, eq, s = pair.partition("=")
        if not eq or not UNIT_RE.fullmatch(t) or not UNIT_RE.fullmatch(s) or not t.endswith(".timer") or not s.endswith(".service") or t in timers:
            p.error("invalid or duplicate timer/service binding")
        timers[t] = s
    result = probe(a.target, a.expected_host, a.identity, a.known_hosts,
                   a.active_service, timers, a.previous_boot_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["check_status"] == "PASS" else 2

if __name__ == "__main__":
    sys.exit(main())
