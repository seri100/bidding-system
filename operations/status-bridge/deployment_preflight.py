#!/usr/bin/env python3
"""Read-only, one-session preflight for an already-authorized Linux host.

No cloud calls, credential prompts, raw config/command output, writes, installs,
service starts or scheduler changes. The report is for the authorized operator
only, not for upload. A local pass is not proof of OAuth, NAS or unit integrity.
"""
import argparse
import configparser
import datetime as dt
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import stat
import subprocess
import time

REMOTE = "bid-status-onedrive"
SCOPES = {"Files.ReadWrite.AppFolder", "offline_access"}
MAX_CONFIG = 128 * 1024
UNIT_RE = re.compile(r"[A-Za-z0-9_.:@-]{1,180}\.(?:service|timer)")
STATE_RE = re.compile(r"[A-Za-z0-9_-]{1,48}")
FIELDS = ("Id", "LoadState", "ActiveState", "SubState", "UnitFileState", "Result",
          "ExecMainStatus", "Triggers", "LastTriggerUSec", "NextElapseUSecRealtime",
          "NextElapseUSecMonotonic", "TimeoutStartUSec", "NRestarts")
IDENTITY_RE = re.compile(r"[A-Za-z0-9_.-]{1,100}")
COMMON = ("bid-", "bid_", "main_send.", "lh6-", "exroad", "kepco", "water",
          "kiscon", "g2b-notice-watch.", "ssh.", "sshd.", "tailscaled.", "cron.")
LIMIT = 100


def safe_run(args, deadline, max_seconds=12):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None, ""
    try:
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("RCLONE_")}
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=min(remaining, max_seconds), text=True,
                                encoding="utf-8", errors="replace", env=env)
        return result.returncode, result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return None, ""


def config_summary(path):
    """Only fixed booleans/counts leave this function, including parse failures."""
    result = {"state": "unverified", "onedrive_remote_count": None,
              "dedicated_remote_present": None, "dedicated_declared_app_scopes": None,
              "dedicated_personal_drive": None, "dedicated_app_folder_declared": None,
              "dedicated_root_folder_override_present": None, "parent_private": None}
    try:
        st = path.lstat()
        parent = path.parent.lstat()
        result["parent_private"] = (stat.S_ISDIR(parent.st_mode) and
                                    parent.st_uid == os.geteuid() and
                                    not parent.st_mode & 0o077)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            result["state"] = "not_private_regular_owned"
            return result
        if st.st_size > MAX_CONFIG:
            result["state"] = "too_large"
            return result
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            current = os.fstat(f.fileno())
            if (not stat.S_ISREG(current.st_mode) or current.st_uid != os.geteuid()
                    or current.st_mode & 0o077 or current.st_size > MAX_CONFIG
                    or (st.st_dev, st.st_ino) != (current.st_dev, current.st_ino)):
                result["state"] = "changed_or_not_private"
                return result
            raw = f.read(MAX_CONFIG + 1)
        if len(raw) > MAX_CONFIG:
            result["state"] = "too_large"
            return result
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.read_string(raw.decode("utf-8"))
        if parser.defaults():
            result["state"] = "ambiguous_config"
            return result
        result["state"] = "parsed_local_declarations"
        result["onedrive_remote_count"] = sum(parser[s].get("type") == "onedrive"
                                               for s in parser.sections())
        result["dedicated_remote_present"] = parser.has_section(REMOTE)
        if result["dedicated_remote_present"]:
            section = parser[REMOTE]
            result["dedicated_declared_app_scopes"] = (
                section.get("type") == "onedrive" and
                set(section.get("access_scopes", "").split()) == SCOPES)
            result["dedicated_personal_drive"] = section.get("drive_type") == "personal"
            if section.get("type") == "onedrive":
                mode = section.get("app_folder", "").strip().lower()
                result["dedicated_app_folder_declared"] = (
                    True if mode == "true" else False if mode == "false" else None)
                result["dedicated_root_folder_override_present"] = bool(
                    section.get("root_folder_id", "").strip())
    except FileNotFoundError:
        result["state"] = "absent"
    except (OSError, UnicodeError, configparser.Error, ValueError):
        result["state"] = "unreadable_or_non_ini"
    return result


def rclone_summary(deadline, home, runner=safe_run):
    output = {"installed": shutil.which("rclone") is not None, "version": None,
              "help_access_scopes": None, "help_root_folder_id": None,
              "help_app_folder": None,
              "rclone_env_override_present": any(k.upper().startswith("RCLONE_")
                                                  for k in os.environ),
              "actual_oauth_scopes": "UNVERIFIED", "config_candidates": {}}
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or str(home / ".config"))
    for label, path in {
        "default_xdg": xdg / "rclone" / "rclone.conf",
        "legacy_home": home / ".rclone.conf",
        "bridge_dedicated": home / ".config" / "bid-status-bridge" / "rclone.conf",
    }.items():
        output["config_candidates"][label] = config_summary(path)
    if output["installed"]:
        rc, ver = runner(["rclone", "--config", "/dev/null", "version"], deadline)
        if rc == 0:
            first = ver.splitlines()[0] if ver.splitlines() else ""
            if re.fullmatch(r"rclone v[0-9A-Za-z.+-]{1,50}", first):
                output["version"] = first
        rc, help_text = runner(["rclone", "--config", "/dev/null", "help",
                                "backend", "onedrive"], deadline)
        if rc == 0:
            # Parse only exact option headings; an option's presence is not a
            # proof of supported release, working OAuth, or usable app root.
            for option in ("access_scopes", "root_folder_id", "app_folder"):
                flag = "--onedrive-" + option.replace("_", "-")
                output["help_" + option] = bool(re.search(
                    r"(?m)^\s*(?:#{1,6}\s+)?" + re.escape(flag) + r"(?=\s|$)", help_text))
    return output


def parse_units(text, expected_names):
    units = {}
    for block in text.split("\n\n"):
        pairs = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        name = pairs.get("Id")
        if name not in expected_names:
            continue
        fields = {}
        for field in FIELDS[1:]:
            val = pairs.get(field, "")
            if field == "Triggers":
                values = val.split()
                if all(UNIT_RE.fullmatch(v) for v in values):
                    fields[field] = values
            elif field in ("LastTriggerUSec", "NextElapseUSecRealtime",
                           "NextElapseUSecMonotonic", "TimeoutStartUSec"):
                if re.fullmatch(r"[0-9A-Za-z :.+/-]{0,100}", val):
                    fields[field] = val
            elif STATE_RE.fullmatch(val):
                fields[field] = val
        units[name] = fields
    return units


def manager_summary(deadline, user=False, runner=safe_run):
    base = ["systemctl"] + (["--user"] if user else [])
    rc, raw = runner(base + ["list-unit-files", "--no-pager", "--no-legend",
                              "--type=timer,service"], deadline)
    if rc != 0:
        return {"state": "unobserved", "units": {}, "other_timer_count": None}
    names = {line.split()[0] for line in raw.splitlines()
             if line.split() and UNIT_RE.fullmatch(line.split()[0])}
    selected = sorted(n for n in names if n.startswith(COMMON))
    other_timer_count = sum(n.endswith(".timer") and n not in selected for n in names)
    if len(selected) > LIMIT:
        return {"state": "over_limit", "units": {}, "other_timer_count": other_timer_count}
    if not selected:
        return {"state": "no_matching_installed_units", "units": {},
                "other_timer_count": other_timer_count}
    rc, raw = runner(base + ["show", "--no-pager", "--property=" + ",".join(FIELDS),
                              "--"] + selected, deadline)
    units = parse_units(raw, set(selected)) if rc == 0 else {}
    return {"state": "observed" if rc == 0 and set(units) == set(selected) else "partial",
            "units": units, "other_timer_count": other_timer_count}


def inspect(expected_host, expected_user):
    hostname = socket.gethostname()
    user = pwd.getpwuid(os.geteuid()).pw_name
    result = {"schema": 1, "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "identity_match": hostname == expected_host and user == expected_user,
              "scope": "preflight inventory only; no cloud calls or configuration changes",
              "nas_sync": "UNVERIFIED", "no_send": "UNVERIFIED",
              "oauth": "UNVERIFIED", "independent_read": "UNVERIFIED",
              "schedule_collision_review": "UNVERIFIED"}
    if not result["identity_match"]:
        result["state"] = "HOLD_IDENTITY_MISMATCH"
        return result
    result["state"] = "OBSERVED_ONLY"
    deadline = time.monotonic() + 65
    disk = shutil.disk_usage("/")
    result["root_disk_free_mib"] = disk.free // (1024 * 1024)
    result["root_disk_used_pct"] = round(100 * disk.used / disk.total, 1)
    try:
        result["load_1_5_15"] = list(os.getloadavg())
    except OSError:
        result["load_1_5_15"] = None
    result["system_manager"] = manager_summary(deadline)
    result["user_manager"] = manager_summary(deadline, user=True)
    result["rclone"] = rclone_summary(deadline, Path.home())
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--expected-host", required=True)
    p.add_argument("--expected-user", required=True)
    a = p.parse_args()
    if not all(IDENTITY_RE.fullmatch(x) for x in (a.expected_host, a.expected_user)):
        p.error("invalid expected identity")
    result = inspect(a.expected_host, a.expected_user)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["identity_match"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
