#!/usr/bin/env python3
"""Atomic execution/checkpoint evidence; never marks procurement integrity PASS."""
import datetime
import json
import os
import pathlib
import sys
import tempfile

phase, agency = sys.argv[1:]
assert agency in {"d2b", "nr", "kepco", "road", "water"}
assert phase in {"begin", "skip", "finish"}

root = pathlib.Path(os.environ.get(
    "BID_EXECUTION_STATE_ROOT",
    "/home/bidadmin/bid-sync/outbox/data",
))
root.mkdir(parents=True, exist_ok=True)
state_path = root / f"B_EXECUTION_STATE_{agency}.json"
try:
    old = json.loads(state_path.read_text())
except (OSError, ValueError):
    old = {}

now = datetime.datetime.now(datetime.timezone.utc).isoformat()
invocation = os.environ.get("INVOCATION_ID", "")


def newest(pattern):
    matches = list(root.glob(pattern))
    return max(matches, key=lambda item: item.stat().st_mtime) if matches else None


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def checkpoint_for(current_agency, started_at):
    patterns = {
        "d2b": "D2B_FULL14_VALIDATION_*.json",
        "nr": "NR_FULL_VALIDATION_*.json",
        "kepco": "KEPCO_CORE_COVERAGE_NO_SEND_*.json",
        "road": "ROAD_B_NO_SEND_*.json",
        "water": "WATER_B_NO_SEND_*.json",
    }
    evidence = newest(patterns[current_agency])
    if evidence is None:
        return {
            "checkpoint_result": "UNVERIFIED",
            "fresh_for_execution": False,
            "reason": "NO_EVIDENCE_FILE",
            "notices": [],
        }

    try:
        started_epoch = datetime.datetime.fromisoformat(
            str(started_at).replace("Z", "+00:00")
        ).timestamp()
    except (TypeError, ValueError):
        started_epoch = 0
    fresh = evidence.stat().st_mtime >= started_epoch - 5
    data = load(evidence)
    notices = []
    summary = {}

    if current_agency == "d2b":
        for row in data.get("records", []):
            notice = str(row.get("공고번호") or "")
            if notice:
                notices.append({
                    "notice_id": notice,
                    "revision": str(row.get("차수") or ""),
                    "checkpoint_result": "UNVERIFIED",
                    "source_status": row.get("status"),
                    "reasons": row.get("review_reasons") or [],
                })
        summary = {
            "complete": data.get("complete"),
            "functional_validation_complete": data.get("functional_validation_complete"),
            "active_missing_region": data.get("active_missing_region") or [],
            "active_missing_estimated_price": data.get("active_missing_estimated_price") or [],
            "document_issue_count": len(data.get("document_review_issues") or []),
        }
    elif current_agency == "nr":
        for row in data.get("records", []):
            notice = str(row.get("공고번호") or "")
            if notice:
                notices.append({
                    "notice_id": notice,
                    "revision": notice.rsplit("-", 1)[-1] if "-" in notice else "",
                    "checkpoint_result": "UNVERIFIED",
                    "attachment_status": row.get("첨부상태"),
                    "revision_check": row.get("차수검증"),
                })
        summary = {
            "list_complete": data.get("list_complete"),
            "official_displayed_totals": data.get("official_displayed_totals") or [],
            "source_exposed_rows": data.get("source_exposed_rows"),
            "blockers": data.get("source_completeness_blockers") or [],
            "all_target_texts_present": data.get("all_target_texts_present"),
            "all_attachments_saved": data.get("all_attachments_saved"),
        }
    elif current_agency == "kepco":
        for notice, item in (data.get("verified") or {}).items():
            notices.append({
                "notice_id": notice,
                "revision": str(item.get("revision") or ""),
                "checkpoint_result": "UNVERIFIED",
                "detail_evidence": item.get("report"),
            })
        for notice in data.get("pending") or []:
            notices.append({
                "notice_id": str(notice),
                "revision": "",
                "checkpoint_result": "FAIL",
                "reason": "PENDING_DETAIL",
            })
        summary = {
            "core_coverage_complete": data.get("core_coverage_complete"),
            "remaining_requirements": data.get("remaining_requirements") or [],
        }
    elif current_agency == "road":
        review = data.get("official_document_review") or {}
        for row in review.get("records") or []:
            notices.append({
                "notice_id": str(row.get("bid") or ""),
                "revision": str(row.get("official_revision") or ""),
                "checkpoint_result": "UNVERIFIED",
                "attachment_sha256": (row.get("attachment_identity") or {}).get("sha256"),
            })
        for row in review.get("errors") or []:
            notices.append({
                "notice_id": str(row.get("bid") or ""),
                "revision": "",
                "checkpoint_result": "FAIL",
                "reason": row.get("error"),
            })
        summary = {
            "requested": review.get("requested"),
            "verified": review.get("verified"),
            "all_candidates_verified": review.get("all_candidates_verified"),
            "source_coverage": review.get("source_coverage"),
        }
    else:
        review = data.get("official_document_review") or {}
        for row in review.get("notices") or []:
            notices.append({
                "notice_id": str(row.get("bid") or row.get("공고번호") or ""),
                "revision": str(row.get("official_revision") or row.get("차수") or ""),
                "checkpoint_result": "UNVERIFIED",
                "review_status": row.get("status"),
            })
        for row in data.get("historical_expired_targets") or []:
            notices.append({
                "notice_id": str(row.get("bid") or row.get("공고번호") or ""),
                "revision": str(row.get("official_revision") or row.get("차수") or ""),
                "checkpoint_result": "UNVERIFIED",
                "review_status": row.get("review_status"),
                "deadline": row.get("입찰마감일시"),
            })
        for row in review.get("errors") or []:
            notices.append({
                "notice_id": str(row.get("bid") or ""),
                "revision": "",
                "checkpoint_result": "FAIL",
                "reason": row.get("error"),
            })
        summary = {
            "active_matched": data.get("active_matched"),
            "historical_expired_count": data.get("historical_expired_count"),
            "requested": review.get("requested"),
            "reviewed": review.get("reviewed"),
            "all_candidates_reviewed": review.get("all_candidates_reviewed"),
            "pending_candidates": review.get("pending_candidates") or [],
        }

    return {
        "checkpoint_result": "UNVERIFIED",
        "fresh_for_execution": fresh,
        "evidence_path": str(evidence),
        "evidence_generated_at": data.get("generated_at") or data.get("end"),
        "summary": summary,
        "notices": notices,
    }


if phase == "begin":
    state = {
        "agency": agency,
        "execution": "running",
        "started_at": now,
        "invocation_id": invocation,
        "integrity": "UNVERIFIED",
        "previous_execution": old.get("execution"),
        "previous_finished_at": old.get("finished_at"),
        "previous_checkpoint": old.get("checkpoint"),
        "consecutive_failures": old.get("consecutive_failures", 0),
    }
elif phase == "skip":
    if (
        not invocation
        or old.get("invocation_id") != invocation
        or old.get("execution") != "running"
    ):
        sys.exit(0)
    state = {
        **old,
        "execution": "skipped",
        "skip_reason": "agency lock already held",
    }
else:
    result = os.environ.get("SERVICE_RESULT", "unknown")
    was_skipped = result == "success" and old.get("execution") == "skipped"
    state = {
        **old,
        "agency": agency,
        "execution": "skipped" if was_skipped else (
            "success" if result == "success" else "failed"
        ),
        "service_result": result,
        "exit_code": os.environ.get("EXIT_CODE", ""),
        "exit_status": os.environ.get("EXIT_STATUS", ""),
        "finished_at": now,
        "invocation_id": invocation,
        "integrity": "UNVERIFIED",
        "consecutive_failures": (
            int(old.get("consecutive_failures", 0))
            if was_skipped
            else (0 if result == "success" else int(old.get("consecutive_failures", 0)) + 1)
        ),
    }
    if not was_skipped:
        state["checkpoint"] = checkpoint_for(agency, old.get("started_at"))

fd, temporary = tempfile.mkstemp(prefix="." + state_path.name + ".", dir=root)
try:
    with os.fdopen(fd, "w") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, state_path)
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)