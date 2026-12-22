"""Disable only the verified legacy road lifecycle cron after timer activation."""
from datetime import datetime
from pathlib import Path
import subprocess

HOME = Path("/home/bidadmin")
TIMER = "bid-b-road-lifecycle.timer"
EXPECTED = ("15,45 7-21 * * 1-5 /bin/bash "
            "/home/bidadmin/bid-sync/run_road_lifecycle_readonly.sh "
            "# BID_B_ROAD_LIFECYCLE_READONLY_V1")
DISABLED = "# DISABLED_BY_ROAD_SYSTEMD_20261222 "

def read_cron():
    return subprocess.check_output(["crontab", "-l"], text=True)

def active_road_lines(text):
    return [line for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
            and "/home/bidadmin/bid-sync/run_road_lifecycle_readonly.sh" in line]

def main():
    for verb in ("is-enabled", "is-active"):
        subprocess.check_call(["systemctl", verb, TIMER])
    for extension in ("service", "timer"):
        name = "bid-b-road-lifecycle." + extension
        installed = Path("/etc/systemd/system") / name
        prepared = HOME / "bid-sync/recovery-v1/proposed" / name
        if installed.read_bytes() != prepared.read_bytes():
            raise SystemExit("Installed unit differs from reviewed unit")
    before = read_cron()
    targets = active_road_lines(before)
    if not targets:
        print("CRON_ALREADY_DISABLED")
        return
    if targets != [EXPECTED]:
        raise SystemExit("Unexpected road cron entries; no changes made")
    after = "".join(
        DISABLED + line if line.rstrip("\r\n") == EXPECTED else line
        for line in before.splitlines(keepends=True)
    )
    if active_road_lines(after):
        raise SystemExit("Active legacy road cron remains; no changes made")
    backup_dir = HOME / "bid-sync/backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / ("crontab_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                           + "_before_road_lifecycle_systemd.txt")
    with backup.open("x") as stream:
        stream.write(before)
    backup.chmod(0o600)
    if read_cron() != before:
        raise SystemExit("Crontab changed during review; no changes made")
    subprocess.run(["crontab", "-"], input=after, text=True, check=True)
    actual = read_cron()
    if actual != after:
        raise SystemExit("Crontab verification differs; inspect before retry")
    restored = actual.replace(DISABLED + EXPECTED, EXPECTED)
    if restored != before:
        raise SystemExit("Unrelated cron verification failed")
    print("CRON_DISABLED target=road_lifecycle unrelated_entries=unchanged")
    print("BACKUP", backup)

if __name__ == "__main__":
    main()
