"""Pure guards for a read-only NR Calendar shadow.

This module contains no credentials, calendar identifiers, event identifiers,
network locations, or write operations. Production adapters may use these
functions only after obtaining Calendar data with a read-only OAuth scope.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any, Mapping, Sequence

BID_PATTERN = re.compile(r"\d{4}-\d{2}-\d{6}-\d{2}")


def validate_no_send_snapshot(snapshot: Mapping[str, Any]) -> None:
    """Fail closed unless the latest official snapshot is complete."""
    if snapshot.get("list_complete") is not True:
        raise ValueError("official list is incomplete")
    if snapshot.get("source_completeness_blockers"):
        raise ValueError("source completeness blockers remain")
    if snapshot.get("all_target_texts_present") is not True:
        raise ValueError("target text is incomplete")
    if snapshot.get("all_attachments_saved") is not True:
        raise ValueError("target attachments are incomplete")
    if snapshot.get("production_ready_count") != 0:
        raise ValueError("NO_SEND snapshot unexpectedly permits production")


def _event_time(value: Mapping[str, Any] | None) -> str:
    if not isinstance(value, Mapping):
        return ""
    token = str(value.get("dateTime") or value.get("date") or "")
    return token[:19].replace("T", " ")


def expected_marker(record: Mapping[str, Any]) -> tuple[str, str]:
    """Return the production policy's 30-minute bid-start marker."""
    start_text = str(record.get("입찰개시일시") or "")[:19]
    start = datetime.strptime(start_text, "%Y-%m-%d %H:%M:%S")
    return start_text, (start + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")


def event_notice_no(event: Mapping[str, Any]) -> str:
    private = (
        event.get("extendedProperties", {})
        .get("private", {})
    )
    value = str(private.get("bid_no") or "").strip()
    if value:
        return value
    description = str(event.get("description") or "")
    match = re.search(r"(?:^|\n)공고번호\s*[:：]\s*([^\n]+)", description)
    return match.group(1).strip() if match else ""


def classify_active(
    record: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    notice_no = str(record.get("공고번호") or "").strip()
    if not BID_PATTERN.fullmatch(notice_no):
        raise ValueError("invalid notice identity")
    matches = [
        event
        for event in events
        if event_notice_no(event) == notice_no
        and event.get("status") != "cancelled"
    ]
    if len(matches) > 1:
        action = "duplicate_blocker"
    elif not matches:
        action = "create"
    else:
        expected_start, expected_end = expected_marker(record)
        action = "skip" if (
            _event_time(matches[0].get("start")) == expected_start
            and _event_time(matches[0].get("end")) == expected_end
        ) else "update"
    return {
        "notice_no": notice_no,
        "state": "active",
        "action": action,
        "match_count": len(matches),
    }


def classify_cancel(
    notice_no: str,
    events: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if not BID_PATTERN.fullmatch(notice_no):
        raise ValueError("invalid notice identity")
    matches = [
        event
        for event in events
        if event_notice_no(event) == notice_no
        and event.get("status") != "cancelled"
    ]
    if len(matches) > 1:
        action = "duplicate_blocker"
    elif matches:
        action = "delete"
    else:
        action = "skip_cancel_absent"
    return {
        "notice_no": notice_no,
        "state": "cancel",
        "action": action,
        "match_count": len(matches),
    }
