"""Pure guards for a D2B NO_SEND provider/history shadow.

Runtime credentials, recipients, notices, connection details, databases and evidence
stay off GitHub. The installed validator supplies only redacted rows and counts.
"""
import hashlib
import json


class ShadowValidationError(RuntimeError):
    pass


def normalized_rows_sha256(rows):
    payload = json.dumps(
        [list(row) for row in rows],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_immutable_ledger(snapshot_rows, live_rows):
    snapshot = list(snapshot_rows)
    live = list(live_rows)
    if not snapshot:
        raise ShadowValidationError("dispatch ledger is empty")
    if snapshot != live:
        raise ShadowValidationError("immutable snapshot differs from live ledger")
    if any(row[-4] != "SENT" for row in snapshot):
        raise ShadowValidationError("ledger contains a non-final delivery state")
    return {
        "ledger_row_count": len(snapshot),
        "ledger_normalized_sha256": normalized_rows_sha256(snapshot),
        "live_snapshot_equal": True,
    }


def validate_existing_routes(decisions):
    rows = list(decisions)
    if not rows:
        raise ShadowValidationError("no existing delivery route matched validation")
    if any(item != "ALREADY_SENT" for item in rows):
        raise ShadowValidationError("a route could be sent again")
    return {
        "matched_history_count": len(rows),
        "pending_history_count": 0,
        "history_writes": 0,
    }


def validate_provider_dry_runs(results):
    probes = list(results)
    if not probes:
        raise ShadowValidationError("no provider dry-run evidence")
    for result in probes:
        if not result.get("ok") or not result.get("dry_run"):
            raise ShadowValidationError("provider dry-run failed")
        if int(result.get("network_calls") or 0) != 0:
            raise ShadowValidationError("provider attempted a network call")
    return {
        "provider_dry_run_count": len(probes),
        "provider_network_calls": 0,
        "notifications_sent": 0,
    }


def require_positive_case(current_count, prior_evidence, sender_sha, provider_sha):
    if int(current_count or 0) > 0:
        return None
    prior = dict(prior_evidence or {})
    if (
        int(prior.get("current_unexpired_route_count") or 0) < 1
        or prior.get("sender_reference_sha256") != sender_sha
        or prior.get("provider_reference_sha256") != provider_sha
        or int(prior.get("provider_network_calls") or 0) != 0
        or int(prior.get("history_writes") or 0) != 0
        or int(prior.get("calendar_writes") or 0) != 0
    ):
        raise ShadowValidationError("no current or preserved positive sent case")
    return prior.get("evidence_name")
