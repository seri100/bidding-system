#!/usr/bin/env python3
"""Staged Graph writer for an already provisioned, verified private status file.

No OAuth acquisition/refresh, app registration, folder/file creation, sharing,
discovery, deletion or scheduler installation. No live test. The caller must
independently verify actual dedicated delegated AppFolder consent on issuance
and refresh, personal account, app identity, private app root and exact IDs,
hold the existing publisher lock, reconcile any unresolved prior receipt, and
enforce a process-level wall deadline. One writer per role. This is not an
atomic compare-and-swap: a concurrent move/change can race the preflight.

Graph documentation:
https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder
https://learn.microsoft.com/en-us/graph/api/driveitem-put-content
"""
from __future__ import annotations

import datetime as dt
import http.client
import json
import ssl
import time
from dataclasses import dataclass
from urllib.parse import quote

from onedrive_read_candidate import Binding, ID_RE, META_LIMIT, bound_read
from onedrive_get_transport import GRAPH, TOKEN_RE, remaining, success_body
from status_readiness import MAX_BYTES, Observation, inspect, unique_pairs, when


@dataclass(frozen=True)
class WriteResult:
    state: str
    attempted: bool
    reason: str


def valid_binding(b):
    try:
        ids = (b.drive_id, b.app_root_id, b.parent_id, b.file_id)
        return (isinstance(b, Binding) and b.role in ("A", "B")
                and all(isinstance(x, str) and ID_RE.fullmatch(x)
                        and x not in (".", "..") for x in ids)
                and len(set(ids[1:])) == 3)
    except (AttributeError, TypeError):
        return False


def content_path(b):
    return "/drives/" + quote(b.drive_id, safe="") + "/items/" + quote(b.file_id, safe="") + "/content"


def _put_https(path, token, payload, *, deadline, clock):
    conn = resp = None
    try:
        conn = http.client.HTTPSConnection(
            GRAPH, port=443, timeout=remaining(deadline, clock),
            context=ssl.create_default_context())
        conn.set_debuglevel(0)
        conn.request("PUT", "/v1.0" + path, body=payload, headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "text/plain",
            "Content-Length": str(len(payload)),
            "Accept-Encoding": "identity", "Connection": "close"})
        remaining(deadline, clock)
        if conn.sock is not None:
            conn.sock.settimeout(remaining(deadline, clock))
        resp = conn.getresponse()
        remaining(deadline, clock)
        # No redirects, no retry, and no provider error body.
        if resp.status not in (200, 201):
            raise ValueError("upload_status")
        return success_body(resp, conn, META_LIMIT, deadline, clock)
    except Exception:
        raise ValueError("upload_unverified") from None
    finally:
        for x in (resp, conn):
            if x is not None:
                try:
                    x.close()
                except Exception:
                    pass


def make_put(binding, access_token, *, _once=_put_https, _clock=time.monotonic):
    """Pinned HTTPS PUT only; never print or serialize its credential closure.

    The high-level replace_status function validates the payload and journals
    the attempt first. Do not use this low-level callback separately.
    """
    if (not valid_binding(binding) or not isinstance(access_token, str)
            or not TOKEN_RE.fullmatch(access_token)):
        raise ValueError("invalid_binding_or_credential")
    expected = content_path(binding)

    def put(path, payload, *, timeout):
        if (path != expected or type(timeout) not in (float, int)
                or not 0 < timeout <= 10 or not isinstance(payload, bytes)
                or not 0 < len(payload) <= MAX_BYTES):
            raise ValueError("blocked_request")
        deadline = _clock() + timeout
        try:
            result = _once(path, access_token, payload, deadline=deadline, clock=_clock)
            remaining(deadline, _clock)
            if not isinstance(result, bytes) or not 0 < len(result) <= META_LIMIT:
                raise ValueError("response_size")
            return result
        except Exception:
            raise ValueError("upload_unverified") from None
    return put


def replace_status(binding, payload, get, put, record_attempt, *,
                   authorization_verified=False, previous_resolved=False,
                   utcnow=lambda: dt.datetime.now(dt.timezone.utc),
                   monotonic=time.monotonic):
    """Replace one existing status.json and verify exact pinned readback.

    record_attempt must durably record the one run's attempt before returning
    True; it must reject duplicate/concurrent/unresolved runs. No retry. The
    caller records the terminal result durably under its existing lock. A PUT
    timeout or unverified response is ambiguous even if the prior file remains
    readable. Reconcile by independent read, not another PUT.
    """
    attempted = False
    def result(state, reason):
        return WriteResult(state, attempted, reason)
    try:
        if not (authorization_verified is True and previous_resolved is True
                and valid_binding(binding)):
            return result("blocked", "authorization_or_prior_attempt")
        now = when(utcnow())
        obs = Observation(binding.file_id, binding.parent_id, "status.json", now, now, payload)
        candidate = inspect(obs, role=binding.role, file_id=binding.file_id,
                            parent_id=binding.parent_id, now=now)
        if candidate.state not in ("FRESH", "PARTIAL"):
            return result("blocked", "payload_invalid_or_stale")
        before = bound_read(binding, get, utcnow=utcnow, monotonic=monotonic)
        if before.state not in ("FRESH", "PARTIAL", "STALE") or before.observed_at is None:
            return result("blocked", "existing_binding_unverified")
        if before.sha256 == candidate.sha256:
            return result("blocked", "same_payload_no_write")
        if before.observed_at >= candidate.observed_at:
            return result("blocked", "nonmonotonic_observation")
        # Must be durable before any call that could change the provider.
        if record_attempt(candidate.sha256) is not True:
            return result("blocked", "attempt_not_journaled")
        attempted = True
        raw = put(content_path(binding), payload, timeout=10)
        if not isinstance(raw, bytes) or not 0 < len(raw) <= META_LIMIT:
            return result("upload_unverified", "response_invalid")
        response = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
        if (not isinstance(response, dict) or response.get("id") != binding.file_id
                or response.get("name") != "status.json"
                or type(response.get("size")) is not int
                or response["size"] != len(payload)):
            return result("upload_unverified", "response_identity")
        parent = response.get("parentReference")
        if parent is not None and (not isinstance(parent, dict)
                                   or parent.get("id") != binding.parent_id
                                   or parent.get("driveId") != binding.drive_id):
            return result("upload_unverified", "response_parent")
        if any(response.get(k) is not None for k in
               ("remoteItem", "deleted", "malware", "package", "shared", "folder")):
            return result("upload_unverified", "response_facet")
        after = bound_read(binding, get, utcnow=utcnow, monotonic=monotonic)
        if (after.state not in ("FRESH", "PARTIAL") or after.sha256 != candidate.sha256
                or after.observed_at != candidate.observed_at):
            return result("readback_unverified", "readback_mismatch")
        return result("upload_readback_ok", "matching_pinned_bytes")
    except Exception:
        # Never echo provider bodies, IDs, URLs, credentials or callback errors.
        return result("upload_unverified" if attempted else "blocked", "operation_unverified")
