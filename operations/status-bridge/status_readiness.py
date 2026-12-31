#!/usr/bin/env python3
"""Offline reader-side validation for status_bridge.py schema 1.

No Drive/network calls, writes, commands, or credentials. Bind IDs only after
independent provider metadata/ownership verification. A fresh observation is
not a verified upload receipt, healthy service, or a procurement integrity PASS.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import math
import re
from dataclasses import dataclass

FRESH = dt.timedelta(minutes=20)
CLOCK_SKEW = dt.timedelta(seconds=60)
MAX_BYTES = 128 * 1024
SCOPE = "operational metadata only; service success is not data-integrity verification"
ROOT_KEYS = {"schema", "role", "observed_at", "uptime_seconds",
             "root_disk_used_pct", "root_disk_free_mib", "services",
             "g2b_notice", "scope"}
STATES = set("active inactive failed activating deactivating reloading not-found loaded masked enabled disabled static indirect generated success exit-code timeout signal start-limit-hit unknown dead running waiting elapsed exited resource resources protocol watchdog core-dump condition oom-kill".split())
UNIT_RE = re.compile(r"[A-Za-z0-9_.@-]+\.(?:timer|service)")
COMMON = ("ssh.service", "sshd.service", "tailscaled.service", "cron.service")
PREFIX = {
    "A": ("main_send.", "lh6-", "bid-nr", "bid-d2b", "exroad",
          "bid_elec", "kepco", "water", "kiscon"),
    "B": ("bid-b-", "bid-sync.", "g2b-notice-watch."),
}
STATE_KEYS = {"LoadState", "ActiveState", "SubState", "UnitFileState", "Result"}
TIME_KEYS = {"LastTriggerUSec", "NextElapseUSecRealtime"}
REQUIRED_UNIT = {"LoadState", "ActiveState", "SubState"}
NOTICE_KEYS = {"status", "started_at", "finished_at", "last_success_at",
               "recent_7d_covered", "no_send", "new_or_modified", "pages"}


class Invalid(ValueError):
    pass


def need(ok: bool, reason: str) -> None:
    if not ok:
        raise Invalid(reason)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate_json_key")
        result[key] = value
    return result


def when(value):
    need(isinstance(value, (str, dt.datetime)), "invalid_timestamp")
    try:
        t = dt.datetime.fromisoformat(value) if isinstance(value, str) else value
        need(t.utcoffset() is not None, "naive_timestamp")
        return t.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError, TypeError):
        raise Invalid("invalid_timestamp") from None


def int_range(v, low, high):
    return type(v) is int and low <= v <= high


@dataclass(frozen=True)
class Observation:
    # These must come from a direct read of the one verified Drive object,
    # not from a handwritten fixture or from the JSON file itself.
    file_id: str
    parent_id: str
    name: str
    modified_at: dt.datetime
    read_at: dt.datetime
    raw: bytes


@dataclass(frozen=True)
class Assessment:
    state: str  # FRESH / STALE / PARTIAL / UNVERIFIED
    reason: str
    observed_at: dt.datetime | None = None
    modified_at: dt.datetime | None = None
    read_at: dt.datetime | None = None
    sha256: str | None = None


def inspect(obs: Observation, *, role: str, file_id: str, parent_id: str,
            now: dt.datetime) -> Assessment:
    """Validate identity, shape, observation time, provider time and freshness.

    Pin folder and file IDs only after checking unique exact matches, correct
    owner and intended restricted sharing. This function can't establish
    ownership itself. It doesn't output payloads, IDs, unit names or credentials.
    """
    try:
        need(role in PREFIX, "invalid_role")
        need(bool(file_id and parent_id) and obs.file_id == file_id
             and obs.parent_id == parent_id and obs.name == "status.json",
             "unverified_identity")
        need(isinstance(obs.raw, bytes) and 0 < len(obs.raw) <= MAX_BYTES,
             "invalid_payload_size")
        try:
            data = json.loads(obs.raw.decode("utf-8"), object_pairs_hook=unique_pairs,
                              parse_constant=lambda _: (_ for _ in ()).throw(Invalid("nonfinite")))
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            raise Invalid("invalid_json") from None
        need(isinstance(data, dict) and set(data) == ROOT_KEYS,
             "unexpected_payload_fields")
        need(type(data["schema"]) is int and data["schema"] == 1
             and data["role"] == role and data["scope"] == SCOPE,
             "unexpected_schema_role_scope")
        observed, modified, read, now = map(when, (data["observed_at"],
                                                     obs.modified_at, obs.read_at, now))
        need(observed <= modified + CLOCK_SKEW and modified <= read + CLOCK_SKEW
             and read <= now + CLOCK_SKEW and observed <= now + CLOCK_SKEW,
             "inconsistent_timestamps")
        # A fresh Drive modification alone cannot refresh an old observation.
        stamp = dict(observed_at=observed, modified_at=modified, read_at=read,
                     sha256=hashlib.sha256(obs.raw).hexdigest())
        u, disk, free = (data[key] for key in (
            "uptime_seconds", "root_disk_used_pct", "root_disk_free_mib"))
        need(u is None or int_range(u, 0, 10**12), "invalid_metric")
        need(type(disk) in (int, float) and 0 <= disk <= 100
             and math.isfinite(disk) and int_range(free, 0, 10**12),
             "invalid_metric")
        svc = data["services"]
        need(isinstance(svc, dict) and set(svc) == {"observed", "units"}
             and type(svc["observed"]) is bool and isinstance(svc["units"], dict)
             and len(svc["units"]) <= 80, "invalid_services")
        partial = not svc["observed"] or not svc["units"] or u is None
        for unit, fields in svc["units"].items():
            need(UNIT_RE.fullmatch(unit) is not None
                 and (unit in COMMON or unit.startswith(PREFIX[role])),
                 "unexpected_unit")
            need(isinstance(fields, dict), "invalid_unit_fields")
            if fields == {"observed": False} and fields["observed"] is False:
                partial = True
                continue
            need(set(fields) <= STATE_KEYS | TIME_KEYS | {"ExecMainStatus"},
                 "unexpected_unit_fields")
            partial |= not REQUIRED_UNIT <= set(fields) or any(
                fields.get(key) == "unknown" for key in REQUIRED_UNIT)
            for key, value in fields.items():
                if key in STATE_KEYS:
                    need(isinstance(value, str) and value in STATES, "invalid_unit_state")
                elif key in TIME_KEYS:
                    need(isinstance(value, str) and len(value) < 80
                         and re.fullmatch(r"[A-Za-z0-9 :+\-./]+", value) is not None,
                         "invalid_unit_time")
                else:
                    need(int_range(value, -999999, 999999), "invalid_exit_status")
        notice = data["g2b_notice"]
        if role == "A":
            need(notice is None, "unexpected_notice")
        else:
            need(isinstance(notice, dict) and set(notice) <= NOTICE_KEYS
                 and notice.get("status") in ("ok", "partial", "incomplete",
                                                "unknown", "unobserved"),
                 "invalid_notice")
            for key, value in notice.items():
                if key.endswith("_at"):
                    need(when(value) <= now + CLOCK_SKEW, "future_notice_time")
                elif key in ("recent_7d_covered", "no_send"):
                    need(type(value) is bool, "invalid_notice_flag")
                elif key in ("pages", "new_or_modified"):
                    need(int_range(value, 0, 100000), "invalid_notice_count")
        if now - observed >= FRESH or now - read >= FRESH:
            return Assessment("STALE", "observation_or_read_too_old", **stamp)
        if partial:
            return Assessment("PARTIAL", "missing_observation_fields", **stamp)
        return Assessment("FRESH", "readable_status_only", **stamp)
    except (Invalid, TypeError, OverflowError, AttributeError) as err:
        # Avoid echoing malformed content or exception values from external JSON.
        reason = str(err) if isinstance(err, Invalid) else "invalid_input"
        return Assessment("UNVERIFIED", reason)


def observation_streak(history: list[Assessment], *, now: dt.datetime) -> int:
    """Count consecutive distinct direct reads, capped at three.

    Pass only the ordered history for ONE pinned role/object. Clear history
    after role/object changes, failed/ambiguous reads or missed publication.
    Never use this count alone to infer publisher-side upload/readback success.
    Earlier reads age naturally: check their freshness against their own
    read time, and require a fresh final read at the current time.
    """
    now = when(now)
    count = 0
    previous = None
    seen = set()
    for a in history:
        if a.state != "FRESH" or not all((a.observed_at, a.modified_at, a.read_at, a.sha256)):
            count, previous = 0, None
            continue
        if (a.sha256 in seen or a.read_at > now + CLOCK_SKEW
                or not -CLOCK_SKEW <= a.read_at-a.observed_at < FRESH):
            count, previous = 0, None
            continue
        seen.add(a.sha256)
        if previous is not None:
            if not (dt.timedelta(0) < a.observed_at-previous.observed_at < FRESH
                    and a.modified_at > previous.modified_at and a.read_at > previous.read_at):
                count = 0
        count = min(3, count + 1)
        previous = a
    if previous is None or now-previous.observed_at >= FRESH or now-previous.read_at >= FRESH:
        return 0
    return count


def self_test():
    utc = dt.timezone.utc
    base = dt.datetime(2026, 1, 1, 0, 0, tzinfo=utc)
    def payload(i=0, role="B"):
        return {"schema": 1, "role": role,
                "observed_at": (base+dt.timedelta(minutes=i)).isoformat(),
                "uptime_seconds": 300+i, "root_disk_used_pct": 25.1,
                "root_disk_free_mib": 1024,
                "services": {"observed": True, "units": {
                    "ssh.service": {"LoadState": "loaded",
                                    "ActiveState": "active", "SubState": "running"}}},
                "g2b_notice": {"status": "unobserved"} if role == "B" else None,
                "scope": SCOPE}
    def obs(data, i=0, *, raw=None, fid="fixture-file", parent="fixture-folder",
            name="status.json", mod=None, read=None):
        t = base+dt.timedelta(minutes=i)
        return Observation(fid, parent, name, mod or t, read or t,
                           raw if raw is not None else json.dumps(data).encode())
    def inspect_at(o, i=0, role="B"):
        return inspect(o, role=role, file_id="fixture-file", parent_id="fixture-folder",
                       now=base+dt.timedelta(minutes=i))
    cases = 0
    def check(condition):
        nonlocal cases
        assert condition, f"test {cases+1}"
        cases += 1
    check(inspect_at(obs(payload())).state == "FRESH")
    check(inspect_at(obs(payload(role="A")), role="A").state == "FRESH")
    check(inspect_at(obs(payload(role="A"))).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), fid="wrong")).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), parent="wrong")).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), name="other.json")).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), i=20), 20).state == "STALE")
    check(inspect_at(obs(payload(), i=19), 19).state == "FRESH")
    check(inspect_at(obs(payload(3)), 0).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), raw=b'{"role":"A","role":"B"}')).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), raw=b'not-json')).state == "UNVERIFIED")
    check(inspect_at(obs(payload(), raw=b'x'*(MAX_BYTES+1))).state == "UNVERIFIED")
    d = payload(); d["token"] = "fixture"; check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["schema"] = True; check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["observed_at"] = "2026-01-01T00:00:00"
    check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["root_disk_used_pct"] = 101; check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["root_disk_free_mib"] = False; check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["services"]["units"] = {}; check(inspect_at(obs(d)).state == "PARTIAL")
    d = payload(); d["services"]["units"]["ssh.service"] = {"observed": False}
    check(inspect_at(obs(d)).state == "PARTIAL")
    d = payload(); d["services"]["units"]["other.service"] = {}
    check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["services"]["units"]["ssh.service"]["ExecStart"] = "fixture"
    check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["g2b_notice"]["token"] = "fixture"
    check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["g2b_notice"]["last_success_at"] = (base+dt.timedelta(minutes=3)).isoformat()
    check(inspect_at(obs(d)).state == "UNVERIFIED")
    d = payload(); d["services"]["units"]["ssh.service"]["ActiveState"] = "failed"
    check(inspect_at(obs(d)).state == "FRESH") # readable status, NOT healthy!
    a,b,c = [inspect_at(obs(payload(i), i), i) for i in (0,10,20)]
    end = base+dt.timedelta(minutes=20)
    check(observation_streak([a,b,c], now=end) == 3)
    check(observation_streak([a,a,a], now=base) == 0)
    check(observation_streak([a,b,c,c], now=end) == 0)
    check(observation_streak([a,Assessment("UNVERIFIED","missing"),c], now=end) == 1)
    check(observation_streak([c,b,a], now=end) < 3)
    check(observation_streak([a,b,c], now=end+FRESH) == 0)
    check(observation_streak([a,c], now=end) == 1)
    print(f"{cases}/{cases} synthetic checks passed; no Drive or server access")


if __name__ == "__main__":
    self_test()
