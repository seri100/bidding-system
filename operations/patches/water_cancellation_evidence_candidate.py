"""Offline cancellation evidence adapter; no I/O or write/notification authority.

The schema below is a proposed adapter contract, not a live site's API.
All identifiers in tests are invented. A real collector must independently
authenticate the source and establish complete date-window coverage.

Archive-only regression (synthetic inputs, not a current installation claim):
the archived follow-up module at blob 30eb2c843dfa01146d51b5733a2ab737223513ad
does not consume separately supplied cancellation-date snapshots. A later
ordinary-detail record also replaces the whole old row, dropping an extra
cancellation field inserted into that row. Keep cancellation evidence separate.

Integration is deliberately not implemented here. Before enabling any reader,
verify the current collector and actual cancellation-list schema, establish
pagination and cancellation-date scope with evidence, bind original source
hashes, and test continuity through refresh, restart and an empty window.
The tuple keys are an in-memory representation, not an on-disk schema;
a future serializer must preserve identity, atomicity, locking and conflicts.
An unknown revision or unmatched ownership requires review; a positive
cancellation observation does not prove the prior calendar or sending identity.
This candidate neither changes existing follow-ups nor authorizes a calendar
delete, notification, production transition, or restoration from absence.
No live access, deployment, or operational writes were performed.
"""
import datetime as dt
import hashlib
import json
import re
from copy import deepcopy
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
NOTICE = re.compile(r"B[0-9]{10}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SCHEMA = "CANCEL_QUERY_ADAPTER_READONLY_V1"


def exact_day(value):
    if not isinstance(value, str) or not DAY.fullmatch(value):
        raise ValueError("expected ISO date")
    return dt.date.fromisoformat(value)


def instant(value):
    if not isinstance(value, str):
        raise ValueError("expected ISO timestamp")
    value = dt.datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("time zone required")
    return value.astimezone(KST)


def read_snapshot(raw, now):
    """Validate a complete cancellation-date window before using any row."""
    if now.tzinfo is None:
        raise ValueError("observation clock must be aware")
    p = json.loads(raw)
    observed = instant(p["recorded_at"])
    if (p["schema"] != SCHEMA or p["mode"] != "NO_SEND"
            or p["production_send_allowed"] is not False
            or type(p["provider_calls"]) is not int or p["provider_calls"] != 0
            or type(p["calendar_writes"]) is not int or p["calendar_writes"] != 0
            or observed > now):
        raise ValueError("unverified observation")
    q = p["query"]
    if q["date_field"] != "cancellation_date" or q["source_complete"] is not True:
        raise ValueError("wrong or incomplete window")
    start, end = map(exact_day, q["dates"])
    rows = p["rows"]
    total = q["displayed_total"]
    if (start > end or end > observed.date()
            or not isinstance(rows, list) or type(total) is not int
            or type(q["confirmed_unique"]) is not int
            or total < 0 or total != len(rows) or total != q["confirmed_unique"]):
        raise ValueError("inconsistent window counts")
    seen = set()
    validated = []
    for row in rows:
        notice = row["notice_id"]
        pub, cancel = exact_day(row["publication_date"]), exact_day(row["cancellation_date"])
        if (not NOTICE.fullmatch(notice) or notice in seen
                or row["status"] != "공고취소"
                or pub > cancel or not start <= cancel <= end
                or cancel > observed.date()):
            raise ValueError("invalid or ambiguous cancellation row")
        seen.add(notice)
        validated.append((notice, pub.isoformat(), cancel.isoformat()))
    return observed, hashlib.sha256(raw).hexdigest(), validated


def reconcile_cancel_snapshot(ledger, tracked, raw, now):
    """Return independent evidence and review outcomes. No send/delete actions.

    Ledger keys are notice ID + publication date, *not* official revision keys.
    No absence, timestamp, cancellation title, or ID alone authorizes a mutation
    to a calendar, send history, prior detail, or a different official revision.
    """
    try:
        observed, digest, rows = read_snapshot(raw, now)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return deepcopy(ledger), {"snapshot": "HOLD_INVALID_SOURCE", "rows": []}
    result = deepcopy(ledger)
    outcomes = []
    for notice, pub, cancel in rows:
        key = (notice, pub)
        prior = result.get(key)
        candidates = [r for r in tracked if r.get("notice_id") == notice]
        matched = [r for r in candidates if r.get("publication_date") == pub]
        if prior:
            if prior["cancellation_date"] != cancel:
                decision = "HOLD_CONFLICTING_CANCELLATION_DATE"
            elif observed < instant(prior["observed_at"]):
                decision = "HOLD_STALE"
            else:
                # Preserve the first positive evidence; repeat does not create
                # a second cancellation event or erase an earlier observation.
                decision = "ALREADY_OBSERVED"
        else:
            result[key] = {
                "notice_id": notice, "publication_date": pub,
                "cancellation_date": cancel, "observed_at": observed.isoformat(),
                "source_sha256": digest, "official_revision": None,
                "checkpoint_result": "UNVERIFIED", "write_authority": False,
            }
            if len(matched) == 1 and len(candidates) == 1:
                decision = "OBSERVED_TRACKED_REVIEW"
            elif candidates:
                decision = "OBSERVED_IDENTITY_CONFLICT_REVIEW"
            else:
                decision = "OBSERVED_UNTRACKED_REVIEW"
        outcomes.append({"notice_id": notice, "publication_date": pub,
                         "decision": decision, "write_authority": False})
    # An empty cancellation window never implies restoration or active status.
    return result, {"snapshot": "VALIDATED_READONLY", "rows": outcomes}


if __name__ == "__main__":
    # Synthetic fixtures. Never a live query or an actual procurement notice.
    N = "B0000000001"
    PUB = "2030-01-01"
    CANCEL = "2030-01-17"
    NOW = dt.datetime(2030, 1, 18, 1, tzinfo=KST)
    obs = "2030-01-17T15:00:00+09:00"
    old = [{"notice_id": N, "publication_date": PUB,
            "observed_at": "2030-01-01T15:00:00+09:00",
            "last_seen_bid_deadline": "2030-01-10T10:00:00+09:00",
            "last_seen_official_status": "가격입찰", "revision": None}]
    pristine = deepcopy(old)
    fixture = {
        "schema": SCHEMA, "mode": "NO_SEND", "production_send_allowed": False,
        "provider_calls": 0, "calendar_writes": 0, "recorded_at": obs,
        "query": {"date_field": "cancellation_date", "source_complete": True,
                  "dates": ["2030-01-17", "2030-01-17"],
                  "displayed_total": 1, "confirmed_unique": 1},
        "rows": [{"notice_id": N, "publication_date": PUB,
                  "cancellation_date": CANCEL, "status": "공고취소"}],
    }
    encode = lambda o: json.dumps(o, ensure_ascii=False).encode()
    def run(ledger, tracked, fixture):
        return reconcile_cancel_snapshot(ledger, tracked, encode(fixture), NOW)

    ledger, report = run({}, old, fixture)
    key = (N, PUB)
    assert report["rows"][0]["decision"] == "OBSERVED_TRACKED_REVIEW"
    assert ledger[key]["cancellation_date"] == CANCEL
    assert ledger[key]["source_sha256"] == hashlib.sha256(encode(fixture)).hexdigest()
    print("01 later cancellation date, outside original publication window: PASS")
    assert old == pristine and ledger[key]["official_revision"] is None
    assert ledger[key]["checkpoint_result"] == "UNVERIFIED"
    assert ledger[key]["write_authority"] is False
    print("02 prior detail and revision untouched; no write authority: PASS")
    assert run(ledger, old, fixture)[0] == ledger
    assert run(ledger, old, fixture)[1]["rows"][0]["decision"] == "ALREADY_OBSERVED"
    print("03 exact replay: PASS")
    later = deepcopy(fixture); later["recorded_at"] = "2030-01-17T16:00:00+09:00"
    assert run(ledger, old, later)[0] == ledger
    print("04 repeat observation, no duplicate operation: PASS")
    empty = deepcopy(fixture); empty["rows"] = []
    empty["query"].update(displayed_total=0, confirmed_unique=0)
    assert run(ledger, old, empty)[0] == ledger
    print("05 complete empty feed never clears prior cancellation: PASS")
    newer_active = deepcopy(old)
    newer_active[0]["observed_at"] = "2030-01-17T16:30:00+09:00"
    assert run(ledger, newer_active, empty)[0] == ledger
    print("06 newer ordinary detail cannot clear separate ledger: PASS")
    conflicting = deepcopy(fixture)
    conflicting["query"]["dates"] = ["2030-01-16", "2030-01-17"]
    conflicting["rows"][0]["cancellation_date"] = "2030-01-16"
    l, r = run(ledger, old, conflicting)
    assert l == ledger and r["rows"][0]["decision"] == "HOLD_CONFLICTING_CANCELLATION_DATE"
    print("07 conflicting cancellation date: PASS")
    stale = deepcopy(fixture); stale["recorded_at"] = "2030-01-17T14:00:00+09:00"
    assert run(ledger, old, stale)[1]["rows"][0]["decision"] == "HOLD_STALE"
    print("08 older repeat: PASS")
    assert run({}, [], fixture)[1]["rows"][0]["decision"] == "OBSERVED_UNTRACKED_REVIEW"
    print("09 unmatched notice remains review-only: PASS")
    wrong_prior = deepcopy(old); wrong_prior[0]["publication_date"] = "2030-01-02"
    assert run({}, wrong_prior, fixture)[1]["rows"][0]["decision"] == "OBSERVED_IDENTITY_CONFLICT_REVIEW"
    print("10 publication identity conflict: PASS")

    cases = []
    for field, value in [
        ("date_field", "publication_date"), ("source_complete", False),
        ("displayed_total", 2), ("confirmed_unique", True),
        ("dates", ["2030-01-18", "2030-01-18"]),
    ]:
        x = deepcopy(fixture); x["query"][field] = value
        cases.append((field, x))
    for field, value in [
        ("production_send_allowed", True), ("calendar_writes", 1),
        ("provider_calls", False), ("recorded_at", "2030-01-18T02:00:00+09:00"),
        ("recorded_at", "2030-01-17T15:00:00"),
    ]:
        x = deepcopy(fixture); x[field] = value
        cases.append((field, x))
    x = deepcopy(fixture); x["rows"].append(deepcopy(x["rows"][0]))
    x["query"].update(displayed_total=2, confirmed_unique=2)
    cases.append(("duplicate row", x))
    x = deepcopy(fixture); x["rows"][0]["status"] = "가격입찰"
    cases.append(("noncancellation row", x))
    x = deepcopy(fixture); x["rows"][0]["publication_date"] = "2030-01-18"
    cases.append(("reverse dates", x))
    for ix, (label, x) in enumerate(cases, 11):
        l, r = run(ledger, old, x)
        assert l == ledger and r["snapshot"] == "HOLD_INVALID_SOURCE", label
        print(f"{ix:02d} {label}: PASS")
    assert len(cases) == 13
    print("23/23 checks PASS; no live source, writes, or production execution")
