# Water notice status provenance: isolated regression (2026-12-30)

This is an offline candidate, **not installed, not a production readiness result**. The official list and the price-submission interval are distinct concepts; a list-only status observation must not re-date an older detail/deadline or imply an actual calendar, cancellation, revision, or sending result. When list and detail are both available, use the existing linked-evidence path. Do not synthesize a detail hash from a list view.

## Reproduction

The archived module at commit `955fd3f650ff8431668ce5801c3b3409aa656ede` (blob `30eb2c843dfa01146d51b5733a2ab737223513ad`) was saved to an isolated temporary directory as `water_followup_archived11.py`. The current server code has not been compared with that blob; the archive also has a separate documented diff. Only synthetic fixtures (invented IDs, dates, hashes) were used. No production database, notice evidence, credentials, sending, scheduling, or network calls.

Results:
- The archived linked complete list+detail path advances status and retains the agreed deadline.
- A new list-only record does not advance the archived combined status.
- Conflicting duplicate status rows in the linked grid can be collapsed silently by a dictionary, choosing the last status if the detail agrees with it. Reproduced only in a synthetic fixture; no claim that a real source returned duplicates.
- Candidate below stores a separate list-only observation and its timestamp/hash, preserves the existing detail evidence, and refuses absent, ambiguous, stale, conflicting, future, incomplete, or send-enabled input. 12/12 checks passed.

## Integration and rollback

Before actual use: compare current server file fingerprint and actual list record schema/timestamp, coordinate with the existing follow-up and execution recorder, back up both. The candidate only covers an already-tracked notice and a complete, same-posting-day list, and never creates the linked detail evidence. A single-ID list result without the required full-day evidence is only a separate human verification finding until supported by a validated source schema. Keep separately observed status and prior detail distinct; do not let a later old record overwrite a newer list observation. Ensure the production reader preserves the new field (or explicitly replaces it with a genuinely newer detail), deduplicates changes, and emits no writes to provider or calendar. Existing checkpoint result must remain UNVERIFIED. Confirm actual NO_SEND evidence, original and new NAS copies, no duplicate sending, and repeat/restart behavior before acceptance. Restore backup if incompatible. No operation or deployment was performed.

## Candidate and synthetic regression

Save the following as `water_status_provenance11.py` next to the archived module and run `python water_status_provenance11.py` using Python with zoneinfo.

```python
"""Isolated regression; not a deployment script."""
import datetime as dt
import hashlib
import json
import tempfile
from pathlib import Path
from copy import deepcopy

from water_followup_archived11 import (
    KST, complete_window, parse_date, parse_time, observation, update_followups,
    read_json, is_readonly, NOTICE, SCOPE_FILE
)


def merge_list_status(prior, path, now):
    """Candidate: retain a separate list-only observation, not new detail proof."""
    try:
        grid, digest = read_json(path)
        observed = parse_time(grid.get("recorded_at"))
        publication = parse_date(prior.get("publication_date"))
        window = complete_window(grid.get("official_query") or {})
        if (
            grid.get("schema") != "KWATER_POSTED_DATE_COMPARISON_READONLY_V1"
            or not SCOPE_FILE.fullmatch(path.name)
            or not is_readonly(grid)
            or not observed or observed > now
            or not window or not publication or window != (publication, publication)
            or not NOTICE.fullmatch(prior.get("notice_id") or "")
        ):
            return prior, "UNVERIFIED_SOURCE"
        rows = [
            row for row in grid.get("followed_notices", [])
            if row.get("notice_no") == prior["notice_id"]
        ]
        if len(rows) != 1:
            return prior, "AMBIGUOUS_OR_ABSENT"
        status = rows[0].get("current_status")
        if not isinstance(status, str) or not status.strip():
            return prior, "UNVERIFIED_STATUS"
        status = status.strip()
        detail_time = parse_time(prior.get("observed_at"))
        if not detail_time or detail_time > now:
            return prior, "UNVERIFIED_PRIOR"
        latest = prior.get("latest_list_status_observation") or {}
        list_time = parse_time(latest.get("observed_at"))
        if list_time and list_time > now:
            return prior, "UNVERIFIED_PRIOR"
        last_time, last_status = detail_time, prior.get("last_seen_official_status")
        if list_time and list_time >= detail_time:
            last_time, last_status = list_time, latest.get("status")
        if observed < last_time:
            return prior, "STALE"
        if observed == last_time:
            return prior, "REPLAY" if status == last_status else "CONFLICT"
        result = deepcopy(prior)
        result["latest_list_status_observation"] = {
            "status": status, "observed_at": observed.isoformat(),
            "source": path.name, "sha256": digest,
        }
        # Old detail fields, its time/hash, revision and integrity remain untouched.
        return result, "OBSERVED"
    except (AttributeError, OSError, TypeError, ValueError):
        return prior, "UNVERIFIED_SOURCE"


# Synthetic identifiers, dates and data; not a live or archived notice extract.
N = "B0000000001"
DAY = "2030-01-01"
NOW = dt.datetime(2030, 1, 4, 15, tzinfo=KST)
T0 = dt.datetime(2030, 1, 2, 10, tzinfo=KST)
T1 = dt.datetime(2030, 1, 3, 10, tzinfo=KST)
DEADLINE = dt.datetime(2030, 1, 5, 10, tzinfo=KST)


def grid_fixture(status="가격입찰", time=T1):
    return {
        "schema": "KWATER_POSTED_DATE_COMPARISON_READONLY_V1",
        "recorded_at": time.isoformat(),
        "production_send_allowed": False, "calendar_writes": 0, "provider_calls": 0,
        "official_query": {"source_complete": True, "displayed_total": 1,
                           "confirmed_unique": 1, "query_dates": [DAY, DAY]},
        "followed_notices": [{"notice_no": N, "current_status": status}],
    }


def save(path, obj):
    raw = json.dumps(obj, ensure_ascii=False).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def detail_fixture(path, grid_digest):
    return {
        "schema": "KWATER_DEADLINE_FIELD_COMPARISON_READONLY_V1",
        "recorded_at": T1.isoformat(), "list_evidence": path.name,
        "list_evidence_sha256": grid_digest, "production_send_allowed": False,
        "calendar_writes": 0, "provider_calls": 0,
        "notices": [{"notice_no": N, "grid_status": "가격입찰",
                     "current_official_bid_deadline": DEADLINE.isoformat(),
                     "official_page_sha256": "a" * 64}],
    }


def main():
    old = observation(N, dt.date.fromisoformat(DAY), DEADLINE, T0,
                      "참가신청", "prior_detail.json", "b"*64)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        grid_path = root / "WATER_OPEN_POSTING_SCOPE_CHECK_20300103_100000.json"
        detail_path = root / "WATER_OPEN_DETAIL_DATE_CHECK_20300103_100001.json"
        grid = grid_fixture()
        digest = save(grid_path, grid)
        # Archive does not ingest list evidence independently.
        archived = update_followups(root, [old], {}, NOW)[0]
        assert archived["last_seen_official_status"] == "참가신청"
        print("archive list-only status stays old: reproduced")
        detail = detail_fixture(grid_path, digest)
        save(detail_path, detail)
        archived = update_followups(root, [old], {}, NOW)[0]
        assert archived["last_seen_official_status"] == "가격입찰"
        assert archived["last_seen_bid_deadline"] == old["last_seen_bid_deadline"]
        print("archive complete linked pair advances status: PASS")
        # Conflicting duplicate in followed_notices is collapsed by a dict.
        ambiguous = deepcopy(grid)
        ambiguous["followed_notices"].insert(0, {"notice_no": N, "current_status": "취소"})
        digest2 = save(grid_path, ambiguous)
        save(detail_path, detail_fixture(grid_path, digest2))
        archived = update_followups(root, [old], {}, NOW)[0]
        assert archived["last_seen_official_status"] == "가격입찰"
        print("archive duplicate conflicting grid status last wins: reproduced")
        detail_path.unlink()
        # Candidate negative and positive checks, with original detail retained.
        save(grid_path, grid)
        changed, result = merge_list_status(old, grid_path, NOW)
        assert result == "OBSERVED"
        assert changed["latest_list_status_observation"] == {
            "status": "가격입찰", "observed_at": T1.isoformat(),
            "source": grid_path.name, "sha256": digest,
        }
        assert {k:v for k,v in changed.items() if k != "latest_list_status_observation"} == old
        assert changed["checkpoint_result"] == "UNVERIFIED" and changed["revision"] is None
        print("1 observed transition, 2 unchanged full detail and integrity: PASS")
        assert merge_list_status(changed, grid_path, NOW) == (changed, "REPLAY")
        print("3 replay: PASS")
        negative = []
        negative.append((grid_fixture(time=T0-dt.timedelta(minutes=1)), "STALE", changed))
        negative.append((grid_fixture("취소", T1), "CONFLICT", changed))
        negative.append((grid_fixture(time=NOW+dt.timedelta(minutes=1)), "UNVERIFIED_SOURCE", changed))
        negative.append((ambiguous, "AMBIGUOUS_OR_ABSENT", changed))
        incomplete = deepcopy(grid); incomplete["official_query"]["source_complete"] = False
        negative.append((incomplete, "UNVERIFIED_SOURCE", old))
        wrong_day = deepcopy(grid); wrong_day["official_query"]["query_dates"] = ["2030-01-02"]*2
        negative.append((wrong_day, "UNVERIFIED_SOURCE", old))
        sending = deepcopy(grid); sending["production_send_allowed"] = True
        negative.append((sending, "UNVERIFIED_SOURCE", old))
        missing = deepcopy(grid); missing["followed_notices"] = []
        negative.append((missing, "AMBIGUOUS_OR_ABSENT", old))
        empty = deepcopy(grid); empty["followed_notices"][0]["current_status"] = " "
        negative.append((empty, "UNVERIFIED_STATUS", old))
        for ix, (fixture, expected, prior) in enumerate(negative, 4):
            save(grid_path, fixture)
            assert merge_list_status(prior, grid_path, NOW) == (prior, expected)
            print(ix, expected, "PASS")
        print("12/12 candidate checks PASS; no live source or writes")


if __name__ == "__main__":
    main()
```
