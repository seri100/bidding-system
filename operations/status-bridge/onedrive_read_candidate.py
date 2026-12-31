#!/usr/bin/env python3
"""Staged Graph metadata/content adapter for the status bridge; no live client.

Only an independently approved, restricted OneDrive reader may supply GET.
No token handling, discovery, app-root creation, requests, logs or writes are
implemented here. Before binding IDs, verify actual consent (app-folder only),
personal account/drive, app root, unique exact role paths and private access.
A pinned ID is not proof of ownership, privacy or authorization.

The injected get(path, *, timeout, max_bytes) must enforce these limits during
I/O, use only HTTPS graph.microsoft.com/v1.0 for the initial request, require
HTTP 200 for metadata and content (no cached/304 response), disable retries
and metadata redirects, and handle only an approved provider's HTTPS content
redirect without forwarding Authorization or logging its URL. It must reject
all other redirects, avoid returning error bodies, and preserve exact bytes.
Do not broaden permissions on 401/403 or retry on 429. A missing or replaced
file requires explicit re-verification of the binding, never a path fallback.

Provider documentation (reviewed for request/response shape, not actual consent):
https://learn.microsoft.com/en-us/graph/onedrive-sharepoint-appfolder
https://learn.microsoft.com/en-us/graph/api/driveitem-get?view=graph-rest-1.0
https://learn.microsoft.com/en-us/graph/api/driveitem-get-content?view=graph-rest-1.0
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from dataclasses import dataclass
from urllib.parse import quote

from status_readiness import (
    Assessment, Invalid, MAX_BYTES, Observation, inspect, need, unique_pairs, when,
)

META_LIMIT = 64 * 1024
TOTAL_SECONDS = 30
ID_RE = re.compile(r"[A-Za-z0-9_!~.:-]{1,512}")
FIELDS = "id,name,parentReference,eTag,size,lastModifiedDateTime,file,folder,remoteItem,deleted,malware,package,shared"
SELECT = "?%24select=" + FIELDS


@dataclass(frozen=True)
class Binding:
    role: str
    drive_id: str
    app_root_id: str
    parent_id: str
    file_id: str


def bound_read(binding: Binding, get, *,
               utcnow=lambda: dt.datetime.now(dt.timezone.utc),
               monotonic=time.monotonic) -> Assessment:
    """Read only the two pinned item IDs; validate the bytes and identity.

    Metadata before/after is a conservative consistency guard, not an atomic
    provider snapshot or proof of the publisher's identity. Independent server
    receipt/hash and 3 distinct scheduled observations are still required.
    """
    try:
        need(binding.role in ("A", "B"), "invalid_role")
        ids = (binding.drive_id, binding.app_root_id, binding.parent_id, binding.file_id)
        need(all(isinstance(x, str) and ID_RE.fullmatch(x)
                 and x not in (".", "..") for x in ids), "invalid_binding")
        need(len(set(ids[1:])) == 3, "invalid_binding")
        deadline = monotonic() + TOTAL_SECONDS
        base = "/drives/" + quote(binding.drive_id, safe="") + "/items/"
        file_path = base + quote(binding.file_id, safe="")
        parent_path = base + quote(binding.parent_id, safe="")

        def request(path, limit):
            remaining = deadline - monotonic()
            need(remaining > 0, "read_deadline")
            data = get(path, timeout=min(10, remaining), max_bytes=limit)
            need(monotonic() <= deadline, "read_deadline")
            need(isinstance(data, bytes) and 0 < len(data) <= limit, "response_size")
            return data

        def meta(path, item_id, parent_id, name, *, is_file):
            try:
                d = json.loads(request(path + SELECT, META_LIMIT).decode("utf-8"),
                               object_pairs_hook=unique_pairs)
            except (UnicodeError, json.JSONDecodeError, RecursionError):
                raise Invalid("metadata_json") from None
            need(isinstance(d, dict) and d.get("id") == item_id
                 and d.get("name") == name, "item_identity")
            parent = d.get("parentReference")
            need(isinstance(parent, dict) and parent.get("id") == parent_id
                 and parent.get("driveId") == binding.drive_id, "item_parent")
            need(all(d.get(key) is None for key in
                     ("remoteItem", "deleted", "malware", "package", "shared")),
                 "item_facet_unverified")
            facet, other = ("file", "folder") if is_file else ("folder", "file")
            need(isinstance(d.get(facet), dict) and d.get(other) is None,
                 "item_type")
            tag = d.get("eTag")
            need(isinstance(tag, str) and 0 < len(tag) <= 512, "item_etag")
            if not is_file:
                return tag
            size = d.get("size")
            need(type(size) is int and 0 < size <= MAX_BYTES, "file_size")
            return tag, size, when(d.get("lastModifiedDateTime"))

        def folder():
            return meta(parent_path, binding.parent_id, binding.app_root_id,
                        "BidServerStatus-" + binding.role, is_file=False)

        def file():
            return meta(file_path, binding.file_id, binding.parent_id,
                        "status.json", is_file=True)

        folder_before = folder()
        before = file()
        raw = request(file_path + "/content", before[1])
        need(len(raw) == before[1], "content_size_mismatch")
        need(file() == before and folder() == folder_before, "item_changed_during_read")
        read_at = when(utcnow())
        observation = Observation(binding.file_id, binding.parent_id,
                                  "status.json", before[2], read_at, raw)
        return inspect(observation, role=binding.role, file_id=binding.file_id,
                       parent_id=binding.parent_id, now=read_at)
    except Invalid as err:
        # All adapter/validator messages are constant; never echo provider data.
        # The callback may itself throw Invalid carrying arbitrary text, so
        # allowlist messages instead of trusting its exception text.
        allowed = {
            "invalid_role", "invalid_binding", "read_deadline", "response_size",
            "metadata_json", "duplicate_json_key", "item_identity", "item_parent",
            "item_facet_unverified", "item_type", "item_etag", "file_size",
            "invalid_timestamp", "naive_timestamp", "content_size_mismatch",
            "item_changed_during_read",
        }
        return Assessment("UNVERIFIED", str(err) if str(err) in allowed else "read_failed")
    except Exception:
        # Transport exceptions may include private URLs/headers. Do not echo.
        return Assessment("UNVERIFIED", "read_failed")


def self_test():
    import copy
    from status_readiness import SCOPE
    base = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    b = Binding("B", "fixture-drive", "fixture-app", "fixture-folder", "fixture-file")
    folder_meta = {"id": b.parent_id, "name": "BidServerStatus-B", "folder": {},
                   "eTag": "folder-tag",
                   "parentReference": {"id": b.app_root_id, "driveId": b.drive_id}}
    payload = {"schema": 1, "role": "B", "observed_at": base.isoformat(),
               "uptime_seconds": 22, "root_disk_used_pct": 40.0,
               "root_disk_free_mib": 1234, "scope": SCOPE,
               "services": {"observed": True, "units": {"ssh.service": {
                   "LoadState": "loaded", "ActiveState": "active", "SubState": "running"}}},
               "g2b_notice": {"status": "unobserved"}}
    content = json.dumps(payload).encode()
    file_meta = {"id": b.file_id, "name": "status.json", "file": {},
                 "eTag": "file-tag", "size": len(content),
                 "lastModifiedDateTime": base.isoformat(),
                 "parentReference": {"id": b.parent_id, "driveId": b.drive_id}}
    root = "/drives/fixture-drive/items/"
    expected = [root+"fixture-folder"+SELECT, root+"fixture-file"+SELECT,
                root+"fixture-file/content", root+"fixture-file"+SELECT,
                root+"fixture-folder"+SELECT]
    cases = 0

    def run(edit=None, *, binding=b, read_at=base, failure=None, late=False):
        values = [copy.deepcopy(folder_meta), copy.deepcopy(file_meta), content,
                  copy.deepcopy(file_meta), copy.deepcopy(folder_meta)]
        if edit:
            edit(values)
        calls = []
        clock = [0]
        def get(path, *, timeout, max_bytes):
            i = len(calls)
            calls.append(path)
            assert path == expected[i] and 0 < timeout <= 10 and max_bytes <= MAX_BYTES
            if failure == i:
                raise RuntimeError("fixture secret URL")
            value = values[i]
            if late:
                clock[0] += 31
            return value if isinstance(value, bytes) else json.dumps(value).encode()
        result = bound_read(binding, get, utcnow=lambda: read_at, monotonic=lambda: clock[0])
        return result, calls

    def check(condition):
        nonlocal cases
        assert condition, f"case {cases+1}"
        cases += 1

    a, calls = run()
    check(a.state == "FRESH" and calls == expected)
    check(a.sha256 is not None and len(a.sha256) == 64)
    # Same pinned-read flow for A; no B-only notice data.
    a_binding = Binding("A", b.drive_id, b.app_root_id, b.parent_id, b.file_id)
    a_payload = copy.deepcopy(payload)
    a_payload.update(role="A", g2b_notice=None)
    a_content = json.dumps(a_payload).encode()
    a_folder = dict(folder_meta, name="BidServerStatus-A")
    a_file = dict(file_meta, size=len(a_content))
    a_calls = []
    def get_a(path, *, timeout, max_bytes):
        i = len(a_calls)
        a_calls.append(path)
        assert path == expected[i]
        v = [a_folder, a_file, a_content, a_file, a_folder][i]
        return v if isinstance(v, bytes) else json.dumps(v).encode()
    check(bound_read(a_binding, get_a, utcnow=lambda:base).state == "FRESH"
          and a_calls == expected)
    check(run(read_at=base+dt.timedelta(minutes=20))[0].state == "STALE")
    check(run(read_at=base+dt.timedelta(minutes=19))[0].state == "FRESH")
    for key, value in (("id","other"), ("name","status.json.old"), ("file",None),
                       ("folder",{}), ("eTag",""), ("size",True), ("size",0),
                       ("size",MAX_BYTES+1), ("lastModifiedDateTime","invalid"),
                       ("parentReference",{"id":"other","driveId":b.drive_id}),
                       ("parentReference",{"id":b.parent_id,"driveId":"other"}),
                       ("remoteItem",{}), ("deleted",{}), ("shared",{}),
                       ("malware",{}), ("package",{})):
        result, calls = run(lambda x: x[1].update({key:value}))
        check(result.state == "UNVERIFIED" and len(calls)==2)
    for key, value in (("name","BidServerStatus-A"), ("folder",None),
                       ("parentReference",{"id":"outside","driveId":b.drive_id}),
                       ("parentReference",{"id":b.app_root_id,"driveId":"other"}),
                       ("shared",{})):
        result, calls = run(lambda x: x[0].update({key:value}))
        check(result.state == "UNVERIFIED" and len(calls)==1)
    for i,key,value in ((3,"eTag","changed"),(3,"size",len(content)+1),
                        (3,"lastModifiedDateTime",(base+dt.timedelta(seconds=1)).isoformat()),
                        (4,"eTag","changed"),(4,"name","wrong")):
        check(run(lambda x:x[i].update({key:value}))[0].state=="UNVERIFIED")
    check(run(lambda x:x.__setitem__(2,content[:-1]))[0].state=="UNVERIFIED")
    check(run(lambda x:x.__setitem__(2,content+b"x"))[0].state=="UNVERIFIED")
    check(run(lambda x:x.__setitem__(2,b"x"*len(content)))[0].state=="UNVERIFIED")
    wrong_role = content.replace(b'"role": "B"', b'"role": "A"')
    check(run(lambda x:x.__setitem__(2,wrong_role))[0].state=="UNVERIFIED")
    check(run(lambda x:x.__setitem__(1,b'{"id":"one","id":"two"}'))[0].state=="UNVERIFIED")
    check(run(lambda x:x.__setitem__(0,b'x'*(META_LIMIT+1)))[0].state=="UNVERIFIED")
    for i in range(5):
        result,calls = run(failure=i)
        check(result.state=="UNVERIFIED" and result.reason=="read_failed" and len(calls)==i+1)
    check(run(late=True)[0].reason == "read_deadline")
    for role, file_id in (("unknown",b.file_id),("B","../outside"),("B","https://example.com"),
                          ("B",b.parent_id),("B","")):
        result,calls=run(binding=Binding(role,b.drive_id,b.app_root_id,b.parent_id,file_id))
        check(result.state=="UNVERIFIED" and not calls)
    print(f"{cases}/{cases} synthetic adapter checks passed; no OneDrive/network access")


if __name__ == "__main__":
    self_test()
