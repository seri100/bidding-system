"""Retain Water notice follow-ups across successful empty collection windows."""
import datetime as dt
import hashlib
import json
import re
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
NOTICE = re.compile(r"B[0-9]{10}")
SCOPE_FILE = re.compile(r"WATER_OPEN_POSTING_SCOPE_CHECK_[0-9_]+[.]json")
SHA256 = re.compile(r"[0-9a-f]{64}")


def read_json(path):
    raw = path.read_bytes()
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("expected an evidence object")
    return parsed, hashlib.sha256(raw).hexdigest()


def parse_date(value):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def parse_time(value):
    try:
        result = dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return result.replace(tzinfo=KST) if result.tzinfo is None else result.astimezone(KST)


def is_readonly(report):
    return (
        report.get("production_send_allowed") is False
        and report.get("calendar_writes") == 0
        and report.get("provider_calls") == 0
    )


def complete_window(proof):
    total = proof.get("displayed_total")
    dates = proof.get("query_dates") or []
    if (
        proof.get("source_complete") is not True
        or type(total) is not int or total < 0 or total != proof.get("confirmed_unique")
        or len(dates) != 2
    ):
        return None
    start, end = map(parse_date, dates)
    return (start, end) if start and end and start <= end else None


def observation(notice, publication, deadline, observed, status, source, digest):
    return {
        "notice_id": notice,
        "publication_date": publication.isoformat(),
        "last_seen_bid_deadline": deadline.isoformat() if deadline else None,
        "last_seen_official_status": status,
        "observed_at": observed.isoformat(),
        "reference_evidence": source,
        "reference_sha256": digest,
        "revision": None,
        "checkpoint_result": "UNVERIFIED",
    }


def scoped_observations(root, path, now):
    report, digest = read_json(path)
    source = report.get("list_evidence") or ""
    observed = parse_time(report.get("recorded_at"))
    if (
        report.get("schema") != "KWATER_DEADLINE_FIELD_COMPARISON_READONLY_V1"
        or not is_readonly(report) or not SCOPE_FILE.fullmatch(source)
        or observed is None or observed > now
    ):
        return
    grid, grid_digest = read_json(root / source)
    window = complete_window(grid.get("official_query") or {})
    if (
        grid.get("schema") != "KWATER_POSTED_DATE_COMPARISON_READONLY_V1"
        or not is_readonly(grid) or grid_digest != report.get("list_evidence_sha256")
        or not window or window[0] != window[1]
    ):
        return
    linked = {
        row.get("notice_no"): row.get("current_status")
        for row in grid.get("followed_notices", [])
    }
    for row in report.get("notices", []):
        notice_id = row.get("notice_no") or ""
        status = row.get("grid_status")
        deadline = parse_time(row.get("current_official_bid_deadline"))
        if (
            NOTICE.fullmatch(notice_id) and status and linked.get(notice_id) == status
            and deadline and SHA256.fullmatch(row.get("official_page_sha256") or "")
        ):
            yield observation(notice_id, window[0], deadline, observed, status, path.name, digest)


def update_followups(root, old, checkpoint, now):
    current = {}
    for row in old:
        notice_id = row.get("notice_id") or ""
        if NOTICE.fullmatch(notice_id) and parse_time(row.get("observed_at")):
            current[notice_id] = row

    def retain(items):
        for row in items:
            prior = current.get(row["notice_id"], {})
            previous = parse_time(prior.get("observed_at"))
            if previous is None or previous < parse_time(row["observed_at"]):
                current[row["notice_id"]] = row

    for path in sorted(root.glob("WATER_OPEN_DETAIL_DATE_CHECK_*.json"))[-8:]:
        try:
            retain(list(scoped_observations(root, path, now)))
        except (OSError, TypeError, ValueError):
            continue

    window = None
    evidence = checkpoint.get("evidence_path")
    if checkpoint.get("fresh_for_execution") is True and evidence:
        path = root / str(evidence).rsplit("/", 1)[-1]
        report, digest = read_json(path)
        proof = report.get("source_list_proof") or {}
        window = complete_window(proof)
        observed = parse_time(report.get("end"))
        if (
            window and observed and observed <= now and report.get("mode") == "NO_SEND"
            and report.get("production_send_allowed") is False
        ):
            statuses = {
                row.get("notice_id"): row.get("displayed_status")
                for row in proof.get("official_progress", [])
            }
            verified = []
            for target in report.get("verified_targets", []):
                notice_id = target.get("공고번호") or ""
                publication = parse_date(target.get("게시일"))
                deadline = parse_time(target.get("입찰마감일시"))
                if NOTICE.fullmatch(notice_id) and publication and window[0] <= publication <= window[1]:
                    verified.append(observation(
                        notice_id, publication, deadline, observed,
                        statuses.get(notice_id), path.name, digest,
                    ))
            retain(verified)

    followups = []
    for row in sorted(current.values(), key=lambda item: item["notice_id"]):
        deadline = parse_time(row.get("last_seen_bid_deadline"))
        published = parse_date(row.get("publication_date"))
        if not published or (deadline and now > deadline + dt.timedelta(days=7)):
            continue
        followups.append({
            **row,
            "checkpoint_result": "UNVERIFIED",
            "outside_latest_complete_window": (
                not window[0] <= published <= window[1] if window else None
            ),
            "last_seen_deadline_elapsed": now > deadline if deadline else None,
        })
    return followups
