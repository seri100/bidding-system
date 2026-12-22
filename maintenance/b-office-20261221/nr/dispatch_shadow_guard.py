"""Pure guards for a read-only dispatch shadow.

This module intentionally contains no recipients, credentials, provider calls,
network locations, or state-writing operations.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

BID_PATTERN = re.compile(r"\d{4}-\d{2}-\d{6}-\d{2}")
HISTORY_PATTERN = re.compile(
    r"NR:\d{4}-\d{2}-\d{6}-\d{2}(?::\d{10,11})?"
)


def validate_history(keys: set[str]) -> None:
    if not keys:
        raise ValueError("shared history is empty")
    if any(not HISTORY_PATTERN.fullmatch(key) for key in keys):
        raise ValueError("shared history contains an invalid key")


def route_receivers(
    record: Mapping[str, Any],
    *,
    regional_routes: Mapping[str, Sequence[str]],
    electric_nationwide: Sequence[str],
) -> list[str]:
    codes = set(record.get("공종코드목록") or [])
    region = str(record.get("발송지역") or "")
    if codes == {"0037"}:
        return list(electric_nationwide) if region == "전국" else []
    if codes.intersection({"0038", "0039", "0040", "6202"}):
        return list(regional_routes.get(region, ()))
    return []


def history_decision(
    record: Mapping[str, Any],
    receivers: Sequence[str],
    history: set[str],
) -> dict[str, Any]:
    bid = str(record.get("공고번호") or "")
    if not BID_PATTERN.fullmatch(bid):
        raise ValueError("invalid notice identity")
    if record.get("production_send_allowed") is not False:
        raise ValueError("NO_SEND invariant violated")
    if not receivers:
        raise ValueError("unresolved production route")

    legacy = "NR:" + bid
    if legacy in history:
        existing = len(receivers)
        pending = 0
        guard = "legacy_notice_key"
    else:
        keys = {legacy + ":" + receiver for receiver in receivers}
        existing = len(keys & history)
        pending = len(keys - history)
        guard = "recipient_keys"

    return {
        "bid": bid,
        "route_count": len(receivers),
        "existing_history_count": existing,
        "pending_history_count": pending,
        "guard": guard,
    }


def calendar_shadow_bound(
    evidence: Mapping[str, Any],
    *,
    age_seconds: float,
    max_age_seconds: float = 1800,
) -> bool:
    """Return True only for a recent, write-free, internally consistent proof."""
    if age_seconds < 0 or age_seconds > max_age_seconds:
        return False
    if evidence.get("schema") != "nr_calendar_shadow_v1":
        return False
    actions = evidence.get("action_counts")
    if not isinstance(actions, Mapping) or not actions:
        return False
    if set(actions) - {"skip", "skip_cancel_absent"}:
        return False
    if any(not isinstance(value, int) or value < 0 for value in actions.values()):
        return False
    if sum(actions.values()) != evidence.get("calendar_reads"):
        return False
    return (
        evidence.get("calendar_writes") == 0
        and evidence.get("duplicate_count") == 0
        and evidence.get("time_mismatch_count") == 0
        and evidence.get("production_ready") is False
    )
