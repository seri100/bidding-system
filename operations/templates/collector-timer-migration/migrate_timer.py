"""Transactional cron-to-systemd migration using a separately reviewed private config."""
import argparse
import fcntl
import hashlib
import json
import os
import pwd
import re
import subprocess
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

def plan_cron(text, target, marker):
    if not target or "\n" in target or not marker.startswith("# ") or "\n" in marker:
        raise ValueError("Invalid cron target or marker")
    active = [line for line in text.splitlines()
              if line.strip() and not line.lstrip().startswith("#")]
    matches = [line for line in active if line == target]
    if len(matches) > 1:
        raise ValueError("Multiple matching cron entries")
    if not matches:
        if marker + target in text.splitlines():
            return text
        raise ValueError("Expected active cron not found")
    return "".join(marker + line if line.rstrip("\r\n") == target else line
                   for line in text.splitlines(keepends=True))

def restore_target(current, target, marker):
    return "".join(line[len(marker):] if line.rstrip("\r\n") == marker + target else line
                   for line in current.splitlines(keepends=True))

def validate_config(config):
    user = config["user"]
    if user == "root" or not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError("Collector must use a non-root account")
    service, timer = config["service"], config["timer"]
    for name, suffix in ((service, ".service"), (timer, ".timer")):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]*" + re.escape(suffix), name):
            raise ValueError("Invalid unit name")
    if service[:-8] != timer[:-6]:
        raise ValueError("Service and timer names must share a stem")
    for key in ("source_dir", "runner_lock", "runner_path"):
        if not Path(config[key]).is_absolute():
            raise ValueError("Absolute reviewed paths required")
    if set(config["unit_sha256"]) != {service, timer}:
        raise ValueError("Unit digest set differs")
    for value in config["unit_sha256"].values():
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("Invalid unit digest")
    for name in config.get("preserve_timers",[]) + config.get("forbid_active_timers",[]):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]*\.timer",name):
            raise ValueError("Invalid timer reference")
    ZoneInfo(config["timezone"])
    if not config.get("daily_times"):
        raise ValueError("Reviewed daily times are required")
    for value in config["daily_times"]:
        datetime.strptime(value,"%H:%M")
    plan_cron(config["cron_target"] + "\n", config["cron_target"], config["cron_marker"])

def read_units(config):
    result = {}
    for name, expected in config["unit_sha256"].items():
        path = Path(config["source_dir"]) / name
        if path.is_symlink():
            raise ValueError("Review unit file directly, not through a symlink")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Reviewed unit has changed")
        result[name] = data
    text = result[config["service"]].decode("utf-8")
    users = re.findall(r"(?m)^User=(.+)$", text)
    if users != [config["user"]] or "PermissionsStartOnly=true" in text:
        raise ValueError("Unexpected service privilege")
    if re.search(r"(?m)^Exec\w+=[-:@]*[+!]", text):
        raise ValueError("Privileged command prefix is not allowed")
    timer_text=result[config["timer"]].decode("utf-8")
    calendars=re.findall(r"(?m)^OnCalendar=(.+)$",timer_text)
    expected=["*-*-* "+value+":00 "+config["timezone"] for value in config["daily_times"]]
    if calendars!=expected:
        raise ValueError("Timer schedule differs from reviewed cron cadence")
    if re.findall(r"(?m)^Persistent=(.+)$",timer_text)!=["false"]:
        raise ValueError("Cron migration must not introduce catch-up runs")
    if re.findall(r"(?m)^RandomizedDelaySec=(.+)$",timer_text)!=["0"]:
        raise ValueError("Cron migration must not introduce random delay")
    return result

def near_daily_boundary(now, daily_times, margin_seconds=90):
    for value in daily_times:
        hour,minute=map(int,value.split(":"))
        base=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
        if any(abs((base+timedelta(days=offset)-now).total_seconds())<=margin_seconds
               for offset in (-1,0,1)):
            return True
    return False

def transaction(ops, units, before, after, target, marker):
    snapshot = ops.snapshot(units)
    if ops.read_cron() != before:
        raise RuntimeError("Cron changed since review")
    try:
        ops.write_units(units)
        ops.reload()
        if ops.read_cron() != before:
            raise RuntimeError("Cron changed before installation")
        ops.write_cron(after)
        ops.enable()
        ops.verify(units, after)
        ops.verify_preserved()
    except Exception:
        ops.quiesce()
        ops.restore_units(snapshot)
        current = ops.read_cron()
        if current == after:
            ops.write_cron(before)
        else:
            ops.write_cron(restore_target(current, target, marker))
        ops.reload()
        ops.restore_state(snapshot)
        raise

class SystemOps:
    def __init__(self, config):
        self.c = config
        self.unit_dir = Path("/etc/systemd/system")
        self.backup = None
        self.preserved = None

    def command(self, args, check=True, input=None):
        result = subprocess.run(args, text=True, input=input, capture_output=True, timeout=60)
        if check and result.returncode:
            raise RuntimeError("Command failed: " + args[0] + " (exit " + str(result.returncode) + ")")
        return result

    def read_cron(self):
        cmd = ["crontab"]
        if os.geteuid() == 0:
            cmd += ["-u", self.c["user"]]
        return self.command(cmd + ["-l"]).stdout

    def write_cron(self, text):
        self.command(["crontab", "-u", self.c["user"], "-"], input=text)

    def state(self, verb):
        return self.command(["systemctl", verb, self.c["timer"]],check=False).returncode == 0

    def preserved_units(self):
        return {name: self.command(["systemctl","cat",name]).stdout
                for name in self.c.get("preserve_timers",[])}

    def snapshot(self, units):
        self.backup = Path("/var/backups/collector-timer-migration") / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.backup.mkdir(parents=True,mode=0o700)
        self.preserved = self.preserved_units()
        old = {}
        for name in units:
            path = self.unit_dir/name
            if path.is_symlink():
                raise RuntimeError("Unexpected installed unit symlink")
            old[name] = path.read_bytes() if path.exists() else None
            if old[name] is not None:
                (self.backup/name).write_bytes(old[name])
        (self.backup/"crontab.before").write_text(self.read_cron())
        snapshot = {"units":old,"enabled":self.state("is-enabled"),"active":self.state("is-active")}
        (self.backup/"prior-state.json").write_text(json.dumps(
            {"enabled":snapshot["enabled"],"active":snapshot["active"]}))
        return snapshot

    def atomic_write(self, name, data):
        fd, temp = tempfile.mkstemp(prefix=".collector-unit-",dir=str(self.unit_dir))
        try:
            with os.fdopen(fd,"wb") as stream: stream.write(data)
            os.chmod(temp,0o644)
            os.replace(temp,str(self.unit_dir/name))
        finally:
            if os.path.exists(temp): os.unlink(temp)

    def write_units(self, units):
        for name,data in units.items(): self.atomic_write(name,data)

    def reload(self):
        self.command(["systemctl","daemon-reload"])

    def enable(self):
        self.command(["systemctl","enable","--now",self.c["timer"]])

    def quiesce(self):
        self.command(["systemctl","disable","--now",self.c["timer"]],check=False)
        if self.state("is-active"):
            raise RuntimeError("Cannot stop new timer; leave cron disabled for manual recovery")

    def restore_units(self, snapshot):
        for name,data in snapshot["units"].items():
            path=self.unit_dir/name
            if data is None:
                if path.exists(): path.unlink()
            else: self.atomic_write(name,data)

    def restore_state(self, snapshot):
        if snapshot["enabled"]:
            self.command(["systemctl","enable",self.c["timer"]])
        if snapshot["active"]:
            self.command(["systemctl","start",self.c["timer"]])

    def verify(self, units, cron):
        if not self.state("is-enabled") or not self.state("is-active"):
            raise RuntimeError("Timer is not enabled and active")
        if self.read_cron() != cron:
            raise RuntimeError("Installed cron differs")
        for name,data in units.items():
            if (self.unit_dir/name).read_bytes() != data:
                raise RuntimeError("Installed unit differs")

    def verify_preserved(self):
        if self.preserved_units() != self.preserved:
            raise RuntimeError("An unrelated timer definition changed")

def audit_extra_cron(config, before):
    active = [line for line in before.splitlines()
              if line.strip() and not line.lstrip().startswith("#")
              and config["runner_path"] in line]
    if active not in ([], [config["cron_target"]]):
        raise ValueError("Unexpected duplicate runner cron entries")

def audit_root_cron(config, ops):
    if os.geteuid() != 0:
        return
    result = ops.command(["crontab","-u","root","-l"],check=False)
    if result.returncode not in (0,1):
        raise RuntimeError("Cannot audit root crontab")
    text = result.stdout if result.returncode == 0 else ""
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#") and any(
                root in line for root in config.get("cron_audit_roots",[])):
            raise RuntimeError("Root collector cron requires separate review; no changes made")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--config",type=Path,required=True)
    ap.add_argument("--apply",action="store_true")
    args=ap.parse_args()
    config=json.loads(args.config.read_text())
    validate_config(config)
    units=read_units(config)
    ops=SystemOps(config)
    for name,data in units.items():
        installed=ops.unit_dir/name
        if installed.is_symlink() or (installed.exists() and installed.read_bytes()!=data):
            raise SystemExit("Existing unit differs from the reviewed unit; no changes made")
    before=ops.read_cron()
    audit_extra_cron(config,before)
    audit_root_cron(config,ops)
    after=plan_cron(before,config["cron_target"],config["cron_marker"])
    for name in config.get("forbid_active_timers",[]):
        if ops.command(["systemctl","is-active",name],check=False).returncode == 0:
            raise SystemExit("Another equivalent timer is active; review first")
    ops.command(["systemd-analyze","verify"]+
                [str(Path(config["source_dir"])/n) for n in units])
    if not args.apply:
        print("PREFLIGHT_OK: reviewed definitions and cron replacement verified; no changes")
        return
    if os.geteuid()!=0:
        raise SystemExit("Administrator authentication is required for --apply")
    if after==before and ops.state("is-enabled") and ops.state("is-active"):
        ops.verify(units,after)
        print("ALREADY_MIGRATED: verified existing timer and disabled cron")
        return
    if near_daily_boundary(datetime.now(ZoneInfo(config["timezone"])),config["daily_times"]):
        raise SystemExit("Scheduled run is close; retry after it completes. No changes made.")
    os.umask(0o077)
    lock_path=Path(config["runner_lock"])
    with lock_path.open("r+") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit("Collector is running; retry after completion")
        transaction(ops,units,before,after,config["cron_target"],config["cron_marker"])
    print("MIGRATION_OK: timer enabled, matching cron disabled, other timers unchanged")
    print("PRIVATE_BACKUP",ops.backup)
    print(ops.command(["systemctl","list-timers",config["timer"],"--no-pager"]).stdout)

if __name__=="__main__":
    main()
