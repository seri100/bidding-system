"""Pure validation helpers for an agency NO_SEND provider/calendar shadow.

Runtime credentials, recipients, notices, connection details and evidence stay off GitHub.
The installed validator supplies redacted counts and hashes to these guards.
"""
from collections import Counter


class ShadowValidationError(RuntimeError):
    pass


def require_nosend(source):
    if source.get("production_send_allowed") is not False:
        raise ShadowValidationError("production send must remain disabled")
    targets = source.get("targets") or []
    if not targets:
        raise ShadowValidationError("a positive target is required")
    return targets


def validate_shared_history(expected_keys, prepared_keys, delivered_keys):
    expected = list(expected_keys)
    if not expected:
        raise ShadowValidationError("no dispatch routes were produced")
    prepared = Counter(prepared_keys)
    delivered = Counter(delivered_keys)
    bad = [
        key for key in expected
        if prepared[key] != 1 or delivered[key] != 1
    ]
    if bad:
        raise ShadowValidationError("shared history continuity failed")
    return {
        "route_count": len(expected),
        "existing_history_count": len(expected),
        "pending_history_count": 0,
        "history_writes": 0,
    }


def validate_provider_probes(results, expected_template):
    rows = list(results)
    if not rows:
        raise ShadowValidationError("no provider dry-run evidence")
    for result in rows:
        if not result.get("ok") or not result.get("dry_run"):
            raise ShadowValidationError("provider dry-run failed")
        if result.get("template_id") != expected_template:
            raise ShadowValidationError("provider template mismatch")
    return {
        "provider_dry_run_count": len(rows),
        "provider_network_calls": 0,
    }


def classify_calendar(events, expected):
    active = [event for event in events if event.get("status") != "cancelled"]
    if len(active) > 1:
        return {"action": "duplicate_blocker", "match_count": len(active)}
    if not active:
        return {"action": "create", "match_count": 0}
    event = active[0]
    mismatches = [
        field for field in ("start", "end", "summary", "source")
        if event.get(field) != expected.get(field)
    ]
    return {
        "action": "update" if mismatches else "skip",
        "match_count": 1,
        "mismatch_fields": mismatches,
    }
