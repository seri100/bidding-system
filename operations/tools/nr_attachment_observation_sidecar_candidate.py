"""Evidence-only, write-once NR NO_SEND observation sidecar.

Call after the original report is atomically saved, under the existing private
run lock. The original report, raw data and attachment archive are never
modified. A sidecar is local to a run; NAS transport and consumer compatibility
remain separate deployment requirements. Failure is UNVERIFIED, never PASS.
"""
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

BID = re.compile(r"\d{4}-\d{2}-\d{6}-\d{2}")
STAMP = re.compile(r"\d{8}_\d{6}")
SHA = re.compile(r"[0-9a-f]{64}")
SCOPES = ("ACTIVE_TARGET", "HISTORICAL_EXPIRED_FIXTURE")
FLAGS = ("official_attachment_count_verified", "archive_reuse_allowed",
         "production_send_allowed")
MAP_KEYS = ("bid", "official_revision", "official_file_id",
            "official_original_name", "official_directory_id", "name",
            "bytes", "sha256")
SIDECAR = "nr_attachment_observation.json"


def _read(path):
    p = Path(path)
    with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("not a regular input")
        data = f.read(32 * 1024 * 1024 + 1)
        after = os.fstat(f.fileno())
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    if len(data) > 32 * 1024 * 1024 or key(before) != key(after) or key(after) != key(p.lstat()):
        raise ValueError("input oversized or changed")
    return data


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _is_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def _hold(bid, scope, reason):
    return {"bid": bid, "scope": scope, "status": "UNVERIFIED",
            "reasons": [reason], "mapping": [], "chosen_notice": None,
            **dict.fromkeys(FLAGS, False)}


def _observed(row, raw_row, scope, observation, complete):
    bid = row["공고번호"]
    hold = lambda reason: _hold(bid, scope, reason)
    if not isinstance(observation, dict):
        return hold("OBSERVER_RESULT_MISSING")
    if not complete or not isinstance(raw_row, dict):
        return hold("RAW_LIST_BINDING_UNVERIFIED")
    detail = raw_row.get("_상세인자")
    revision = bid.rsplit("-", 1)[1]
    if not isinstance(detail, dict) or detail.get("ggChasu") != revision:
        return hold("RAW_REVISION_UNVERIFIED")
    if observation.get("status") != "EXPOSED_MAPPING_AND_NOTICE_CANDIDATE":
        result = hold("OBSERVER_RESULT_UNVERIFIED")
        reasons = observation.get("reasons")
        if isinstance(reasons, list) and len(reasons) <= 64 and all(
                isinstance(x, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", x) for x in reasons):
            result["reasons"] = sorted(set(result["reasons"] + reasons))
        return result
    if observation.get("reasons") != [] or any(observation.get(k) is not False for k in FLAGS):
        return hold("OBSERVER_GATE_UNVERIFIED")
    mapping = observation.get("mapping")
    manifest = row.get("source_files")
    chosen = observation.get("chosen_notice")
    if not isinstance(mapping, list) or not mapping or not isinstance(manifest, list):
        return hold("MANIFEST_BINDING_UNVERIFIED")
    try:
        normalized = []
        for item in mapping:
            if not isinstance(item, dict) or set(item) != set(MAP_KEYS):
                raise ValueError()
            if item["bid"] != bid or item["official_revision"] != revision:
                raise ValueError()
            for k in ("official_file_id", "official_original_name", "official_directory_id", "name"):
                v = item[k]
                if not isinstance(v, str) or not v.strip() or len(v) > 1024 or any(ord(c) < 32 for c in v):
                    raise ValueError()
            if Path(item["name"]).name != item["name"] or item["name"] in (".", ".."):
                raise ValueError()
            if type(item["bytes"]) is not int or item["bytes"] <= 0 or not _is_sha(item["sha256"]):
                raise ValueError()
            normalized.append(dict(item))
        manifest_set = {(m["name"], m["bytes"], m["sha256"]) for m in manifest
                        if type(m["bytes"]) is int and _is_sha(m["sha256"])}
        mapped_set = {(m["name"], m["bytes"], m["sha256"]) for m in normalized}
        identities = {(m["official_file_id"], m["official_directory_id"]) for m in normalized}
        if (len(manifest_set) != len(manifest) or len(mapped_set) != len(normalized)
                or len(identities) != len(normalized) or manifest_set != mapped_set
                or observation.get("exposed_control_count") != len(normalized)
                or observation.get("fresh_transfer_count") != len(normalized)
                or sum(x == chosen for x in normalized) != 1
                or chosen["official_original_name"] != row.get("공고문파일명")
                or not _is_sha(observation.get("detail_html_sha256"))
                or not _is_sha(observation.get("source_text_sha256"))
                or observation["source_text_sha256"] != row.get("source_text_sha256")):
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError):
        return hold("MANIFEST_BINDING_UNVERIFIED")
    return {"bid": bid, "scope": scope, "status": "EXPOSED_MAPPING_AND_NOTICE_CANDIDATE",
            "reasons": [], "mapping": sorted(normalized, key=lambda x: x["name"]),
            "chosen_notice": dict(chosen),
            "detail_html_sha256": observation["detail_html_sha256"],
            "source_text_sha256": observation["source_text_sha256"],
            **dict.fromkeys(FLAGS, False)}


def build_sidecar(raw_path, report_path, stamp, observations):
    """observations maps (validation_scope, notice_number) to observer results."""
    if not isinstance(stamp, str) or STAMP.fullmatch(stamp) is None:
        raise ValueError("invalid run stamp")
    raw_path, report_path = Path(raw_path), Path(report_path)
    if raw_path.name != "raw.json" or report_path.name != "NR_FULL_VALIDATION_" + stamp + ".json":
        raise ValueError("wrong source name")
    raw_bytes, report_bytes = _read(raw_path), _read(report_path)
    raw, report = json.loads(raw_bytes), json.loads(report_bytes)
    if (report.get("mode") != "NR_FULL_DETAIL_ATTACHMENTS_NO_SEND"
            or type(report.get("production_ready_count")) is not int
            or report["production_ready_count"] != 0
            or not isinstance(raw.get("source_collected_at"), str)
            or raw["source_collected_at"] != report.get("source_collected_at")
            or raw.get("list_complete") is not report.get("list_complete")
            or not isinstance(raw.get("rows"), list)
            or report.get("list_rows") != len(raw["rows"])):
        raise ValueError("unmatched NO_SEND inputs")
    raw_rows = {}
    for row in raw["rows"]:
        bid = row.get("공고번호")
        if bid in raw_rows:
            raise ValueError("duplicate raw notice")
        raw_rows[bid] = row
    all_results, used = [], set()
    for scope, field in zip(SCOPES, ("records", "historical_fixture_records")):
        records = report.get(field)
        if not isinstance(records, list):
            raise ValueError("missing report records")
        for row in records:
            bid = row.get("공고번호")
            if not isinstance(bid, str) or BID.fullmatch(bid) is None:
                raise ValueError("invalid report key")
            key = (scope, bid)
            if row.get("validation_scope") != scope or key in used or row.get("production_send_allowed") is not False:
                raise ValueError("duplicate or unexpected production record")
            used.add(key)
            all_results.append(_observed(row, raw_rows.get(bid), scope, observations.get(key),
                                         raw.get("list_complete") is True))
    if set(observations) - used:
        raise ValueError("unmatched observations")
    return {"schema_version": 1, "run_stamp": stamp, "status": "UNVERIFIED",
            "raw_sha256": _sha(raw_bytes), "report_sha256": _sha(report_bytes),
            "record_count": len(all_results), "records": all_results,
            **dict.fromkeys(FLAGS, False)}


def persist_sidecar(run_dir, report_path, observations):
    """Atomic no-clobber commit; identical retries are idempotent.

    Caller must hold the original run lock. A conflicting existing file is
    retained and reported as UNVERIFIED by the caller, not replaced.
    """
    run = Path(run_dir)
    if not run.is_dir() or run.is_symlink():
        raise ValueError("invalid run directory")
    data = (json.dumps(build_sidecar(run / "raw.json", report_path, run.name, observations),
                       ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    dest = run / SIDECAR
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=run, prefix=".nr-observation-", delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, dest, follow_symlinks=False)
            outcome = "CREATED"
        except FileExistsError:
            if _read(dest) != data:
                raise ValueError("conflicting sidecar retained")
            outcome = "ALREADY_PRESENT"
        fd = os.open(run, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return {"outcome": outcome, "sha256": _sha(data)}
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
