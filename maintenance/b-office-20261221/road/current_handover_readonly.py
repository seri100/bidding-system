"""Read-only Road handover proof for verified current targets.

The operational wrapper supplies paths and credentials. This module contains only
fail-closed checks for shared delivery keys and calendar uniqueness.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def verify_delivery_deduplication(
    targets: Sequence[Mapping[str, Any]],
    recipients_for_row: Callable[[Mapping[str, Any]], Sequence[str]],
    notice_key_for: Callable[[Mapping[str, Any], str], str],
    prepared_lines: Sequence[str],
    delivered_lines: Sequence[str],
) -> list[dict[str, Any]]:
    """Require exactly one prepared and delivered key for every recipient."""
    prepared = set(prepared_lines)
    delivered = set(delivered_lines)
    result: list[dict[str, Any]] = []
    for row in targets:
        bid = str(row["bid_no"])
        keys: list[dict[str, Any]] = []
        for receiver in recipients_for_row(row):
            key = notice_key_for(row, receiver)
            if prepared_lines.count(key) != 1 or delivered_lines.count(key) != 1:
                raise AssertionError(f"delivery history mismatch for {bid}")
            if key not in prepared or key not in delivered:
                raise AssertionError(f"delivery key unavailable for {bid}")
            keys.append(
                {
                    "recipient_sha256": _hash_text(re.sub(r"\D", "", receiver)),
                    "notice_key_sha256": _hash_text(key),
                    "prepared_count": 1,
                    "delivered_count": 1,
                }
            )
        result.append(
            {
                "bid": bid,
                "dedupe_keys": keys,
                "dispatch_decision": "SKIP_ALREADY_DELIVERED",
            }
        )
    return result


def verify_calendar_uniqueness(
    notices: list[dict[str, Any]],
    events: Iterable[Mapping[str, Any]],
    event_bid_no: Callable[[Mapping[str, Any]], str],
) -> None:
    """Require one confirmed event and zero duplicates for every notice."""
    event_list = list(events)
    for notice in notices:
        owned = [
            event
            for event in event_list
            if event_bid_no(event) == notice["bid"]
        ]
        if len(owned) != 1 or owned[0].get("status") != "confirmed":
            raise AssertionError(f"calendar ownership mismatch for {notice['bid']}")
        notice["calendar"] = {
            "confirmed_event_count": 1,
            "duplicate_count": 0,
            "decision": "UNCHANGED_EXISTING",
        }
