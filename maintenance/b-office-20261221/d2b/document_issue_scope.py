"""Partition document-review issues without weakening production gates."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable


def build_issue(record: dict[str, Any]) -> dict[str, Any]:
    reasons = list(record.get("review_reasons") or [])
    if not record.get("참가가능지역"):
        reasons.append("참가가능지역 누락")
    if not record.get("추정가격"):
        reasons.append("추정가격 누락")
    return {
        "bid": record["공고번호"],
        "revision": record["차수"],
        "deadline": record.get("입찰마감일시") or "",
        "reasons": reasons,
    }


def partition_document_issues(
    records: Iterable[dict[str, Any]],
    *,
    now: datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (active, historical) issues keyed by notice identity and deadline."""
    record_list = list(records)
    now_text = now.strftime("%Y-%m-%d %H:%M")
    active_ids = {
        (str(record["공고번호"]), str(record["차수"]))
        for record in record_list
        if record.get("입찰마감일시")
        and record["입찰마감일시"] >= now_text
    }
    issues = [
        build_issue(record)
        for record in record_list
        if record.get("review_reasons")
        or not record.get("참가가능지역")
        or not record.get("추정가격")
    ]
    active = [
        issue
        for issue in issues
        if (str(issue["bid"]), str(issue["revision"])) in active_ids
    ]
    historical = [
        issue
        for issue in issues
        if (str(issue["bid"]), str(issue["revision"])) not in active_ids
    ]
    return active, historical


PRODUCTION_VALIDATION_BLOCKERS = (
    "DISPATCH_BINDING",
    "CALENDAR_BINDING",
    "OWNED_CHANGE_CANCEL_CASE",
    "ROLLBACK",
    "STABILITY_3_NORMAL_RUNS",
)
