#!/usr/bin/env python3
"""B-office recovery health snapshot. Read-only checks plus one atomic JSON output."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

AGENCIES = ("d2b", "nr", "kepco", "road", "water")
TIMERS = {
    "d2b": "bid-b-readonly-d2b.timer",
    "nr": "bid-b-readonly-nr.timer",
    "kepco": "bid-b-readonly-kepco.timer",
    "road": "bid-b-nosend-road.timer",
    "water": "bid-b-nosend-water.timer",
}
SERVICES = {
    "d2b": "bid-b-readonly@d2b.service",
    "nr": "bid-b-readonly@nr.service",
    "kepco": "bid-b-readonly@kepco.service",
    "road": "bid-b-nosend-road.service",
    "water": "bid-b-nosend-water.service",
}
REQUIRED_SERVICES = (
    "bid-b-desktop-commander.service",
    "tailscaled.service",
    "ssh.service",
)
DEFAULT_STATE_ROOT = Path("/home/bidadmin/bid-sync/outbox/data")
STALE_RUNNING_SECONDS = 20 * 60
MIN_FREE_GIB = 5.0


def systemd_properties(unit: str, properties: tuple[str, ...]) -> dict[str, str]:
    command = ["systemctl", "show", unit]
    for item in properties:
        command.extend(("-p", item))
    result = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key] = value
    if result.returncode:
        values["_error"] = result.stderr.strip() or f"systemctl exit {result.returncode}"
    return values


def parse_time(value: object) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-root", type=Path, default=DEFAULT_STATE_ROOT)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_STATE_ROOT)
    args = parser.parse_args()

    state_root = args.state_root.resolve()
    output_root = args.output_root.resolve()
    now = dt.datetime.now(dt.timezone.utc)
    issues: list[dict[str, object]] = []

    disk = shutil.disk_usage("/home/bidadmin")
    free_gib = disk.free / (1024 ** 3)
    if free_gib < MIN_FREE_GIB:
        issues.append({
            "code": "LOW_DISK",
            "free_gib": round(free_gib, 2),
            "threshold_gib": MIN_FREE_GIB,
        })
    if not os.access(output_root, os.W_OK):
        issues.append({"code": "OUTPUT_NOT_WRITABLE", "path": str(output_root)})

    timer_status: dict[str, dict[str, str]] = {}
    for agency, unit in TIMERS.items():
        values = systemd_properties(
            unit,
            ("ActiveState", "UnitFileState", "NextElapseUSecRealtime", "LastTriggerUSec"),
        )
        trigger_unit = SERVICES[agency]
        trigger = systemd_properties(trigger_unit, ("ActiveState", "SubState"))
        timer_status[agency] = {
            "unit": unit,
            "trigger_unit": trigger_unit,
            "trigger_active_state": trigger.get("ActiveState", ""),
            **values,
        }
        if values.get("ActiveState") != "active":
            issues.append({"code": "TIMER_NOT_ACTIVE", "agency": agency, "unit": unit})
        if values.get("UnitFileState") != "enabled":
            issues.append({"code": "TIMER_NOT_ENABLED", "agency": agency, "unit": unit})
        if (
            not values.get("NextElapseUSecRealtime")
            and trigger.get("ActiveState") not in {"activating", "active"}
        ):
            issues.append({"code": "TIMER_NO_NEXT_RUN", "agency": agency, "unit": unit})

    service_status: dict[str, dict[str, str]] = {}
    for unit in REQUIRED_SERVICES:
        values = systemd_properties(unit, ("ActiveState", "SubState", "UnitFileState"))
        service_status[unit] = values
        if values.get("ActiveState") != "active":
            issues.append({"code": "REQUIRED_SERVICE_INACTIVE", "unit": unit})

    executions: dict[str, dict[str, object]] = {}
    for agency in AGENCIES:
        path = state_root / f"B_EXECUTION_STATE_{agency}.json"
        data = load_json(path)
        if not data:
            executions[agency] = {"state": "NOT_YET_RECORDED", "path": str(path)}
            continue

        started = parse_time(data.get("started_at"))
        age_seconds = int((now - started).total_seconds()) if started else None
        execution = str(data.get("execution") or "unknown")
        failures = int(data.get("consecutive_failures") or 0)
        executions[agency] = {
            "state": execution,
            "started_at": data.get("started_at"),
            "finished_at": data.get("finished_at"),
            "age_seconds": age_seconds,
            "consecutive_failures": failures,
            "integrity": data.get("integrity") or "UNVERIFIED",
        }
        if execution == "running" and (age_seconds is None or age_seconds > STALE_RUNNING_SECONDS):
            issues.append({
                "code": "STALE_EXECUTION",
                "agency": agency,
                "age_seconds": age_seconds,
                "threshold_seconds": STALE_RUNNING_SECONDS,
            })
        if failures >= 3:
            issues.append({
                "code": "REPEATED_FAILURES",
                "agency": agency,
                "consecutive_failures": failures,
            })

    payload = {
        "schema": "B_RECOVERY_HEALTH_V1",
        "generated_at": now.isoformat(),
        "overall": "OK" if not issues else "WARN",
        "integrity": "UNVERIFIED",
        "no_send_validation": True,
        "disk_free_gib": round(free_gib, 2),
        "minimum_disk_free_gib": MIN_FREE_GIB,
        "stale_running_seconds": STALE_RUNNING_SECONDS,
        "timers": timer_status,
        "services": service_status,
        "executions": executions,
        "issues": issues,
    }
    output = output_root / "B_RECOVERY_HEALTH.json"
    atomic_json(output, payload)
    print(
        f"[RECOVERY_HEALTH] overall={payload['overall']} issues={len(issues)} "
        f"disk_free_gib={payload['disk_free_gib']} output={output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
