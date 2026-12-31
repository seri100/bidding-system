#!/usr/bin/env python3
"""Bounded one-role private OneDrive read, staged; no OAuth or scheduling.

The caller must first independently approve actual personal app-folder OAuth,
account/drive/owner/privacy, pinned IDs and exact redirect hosts. Supply the
already authorized token in memory only. It is passed to the reviewed worker
over a private stdin pipe, never in argv, environment, files or logs. The
reviewed worker performs only the existing restricted GET calls, no retries,
token acquisition/refresh, folder discovery, writes or permission changes.

The parent enforces a 35-second worker communication timeout in addition to
the adapter's 30-second and transport socket deadlines. On expiry it kills
only its own worker and waits up to two seconds; if exit cannot be confirmed,
return its PID and do not start another read until independently reconciled.
OS process creation or uninterruptible kernel stalls are not guaranteed to be
bounded; keep an outer orchestration deadline too. Linux/POSIX is the staged
target. A successful read is not proof of a healthy server or scheduler.
"""
from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import os
import subprocess
import stat
import sys
import time
from pathlib import Path
from urllib.parse import quote

from onedrive_get_transport import make_get
from onedrive_read_candidate import Binding, bound_read
from status_readiness import (
    Assessment, Observation, MAX_BYTES, inspect, unique_pairs, when,
)

WORKER_TIMEOUT = 35.0
CLEANUP_TIMEOUT = 2.0
INPUT_LIMIT = 48 * 1024
OUTPUT_LIMIT = 4 * ((MAX_BYTES + 2) // 3) + 2048
VALID_STATES = frozenset(("FRESH", "STALE", "PARTIAL"))
# Child stdout is a private pipe, not the terminal or journal. Its only
# permitted payload is a bounded, already schema-validated observation.
# The parent repeats validation before returning it.
SAFE_REASONS = frozenset((
    "invalid_role", "invalid_binding", "read_deadline", "response_size",
    "metadata_json", "duplicate_json_key", "item_identity", "item_parent",
    "item_facet_unverified", "item_type", "item_etag", "file_size",
    "invalid_timestamp", "naive_timestamp", "content_size_mismatch",
    "item_changed_during_read", "read_failed", "invalid_payload_size",
    "unexpected_payload_fields", "unexpected_schema_role_scope",
    "inconsistent_timestamps", "invalid_metric", "invalid_services",
    "unexpected_unit", "invalid_unit_fields", "unexpected_unit_fields",
    "invalid_unit_state", "invalid_unit_time", "invalid_exit_status",
    "unexpected_notice", "invalid_notice", "future_notice_time",
    "invalid_notice_flag", "invalid_notice_count", "invalid_json",
    "nonfinite", "invalid_input", "unverified_identity", "read_unverified",
))


@dataclasses.dataclass(frozen=True)
class ReadResult:
    assessment: Assessment
    observation: Observation | None = dataclasses.field(default=None, repr=False)
    unconfirmed_pid: int | None = None


def failed(reason, pid=None):
    return ReadResult(Assessment("UNVERIFIED", reason), unconfirmed_pid=pid)


def capture(binding, get, **kwargs):
    """Keep the one checked content response in memory, without re-fetching.

    The adapter verifies pinned file/folder metadata, size, pre/post eTag and
    payload. Only non-UNVERIFIED results with the same raw hash are retained.
    This makes the exact observation available to match_publication().
    """
    path = "/drives/" + quote(binding.drive_id, safe="") + "/items/" + quote(
        binding.file_id, safe="") + "/content"
    content = []

    def one_read(target, **opts):
        raw = get(target, **opts)
        if target == path:
            if content:
                raise RuntimeError("duplicate_content_read")
            content.append(raw)
        return raw

    a = bound_read(binding, one_read, **kwargs)
    if a.state not in VALID_STATES or len(content) != 1:
        return failed(a.reason if a.reason in SAFE_REASONS else "read_unverified")
    raw = content[0]
    if (not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES or
            hashlib.sha256(raw).hexdigest() != a.sha256):
        return failed("read_unverified")
    obs = Observation(binding.file_id, binding.parent_id, "status.json",
                      a.modified_at, a.read_at, raw)
    if inspect(obs, role=binding.role, file_id=binding.file_id,
               parent_id=binding.parent_id, now=a.read_at) != a:
        return failed("read_unverified")
    return ReadResult(a, obs)


def encode(result):
    if result.observation is None:
        reason = result.assessment.reason
        return json.dumps({"error":reason if reason in SAFE_REASONS else
                           "read_unverified"}, separators=(",",":")).encode()
    obs = result.observation
    return json.dumps({
        "modified_at": obs.modified_at.isoformat(),
        "read_at": obs.read_at.isoformat(),
        "raw_b64": base64.b64encode(obs.raw).decode("ascii"),
    }, separators=(",",":")).encode()


def decode(binding, output, *, now):
    try:
        if not isinstance(output, bytes) or not 0 < len(output) <= OUTPUT_LIMIT:
            return failed("worker_output")
        data = json.loads(output.decode("utf-8"), object_pairs_hook=unique_pairs)
        if not isinstance(data, dict):
            return failed("worker_output")
        if set(data) == {"error"}:
            return failed(data["error"] if isinstance(data["error"], str) and
                          data["error"] in SAFE_REASONS else "read_unverified")
        if set(data) != {"modified_at", "read_at", "raw_b64"}:
            return failed("worker_output")
        raw = base64.b64decode(data["raw_b64"], validate=True)
        if not 0 < len(raw) <= MAX_BYTES:
            return failed("worker_output")
        obs = Observation(binding.file_id, binding.parent_id, "status.json",
                          when(data["modified_at"]), when(data["read_at"]), raw)
        a = inspect(obs, role=binding.role, file_id=binding.file_id,
                    parent_id=binding.parent_id, now=now)
        return ReadResult(a, obs if a.state in VALID_STATES else None)
    except Exception:
        return failed("worker_output")


def _communicate(command, payload, timeout, *, _popen=subprocess.Popen):
    """Private worker process control. Only fixed reviewed commands in production."""
    proc = None
    try:
        proc = _popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      stderr=subprocess.DEVNULL, shell=False, close_fds=True,
                      env={"LANG":"C.UTF-8", "LC_ALL":"C.UTF-8"},
                      cwd=str(Path(__file__).resolve().parent))
        out, _err = proc.communicate(payload, timeout=timeout)
        if proc.returncode != 0:
            return None, "worker_failed", None
        if len(out) > OUTPUT_LIMIT:
            return None, "worker_output", None
        return out, None, None
    except subprocess.TimeoutExpired:
        reason = "worker_deadline"
    except Exception:
        reason = "worker_failed"
    # Only our own child can be signaled; no process group or service changes.
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.kill()
            # Complete the pipe handling after timeout without resending input.
            # Discard any partial/error output; never log it.
            proc.communicate(timeout=CLEANUP_TIMEOUT)
        except Exception:
            if proc.poll() is None:
                reason = "worker_exit_unconfirmed"
                pending_pid = proc.pid
            else:
                pending_pid = None
        else:
            pending_pid = None
        finally:
            for stream in (proc.stdin, proc.stdout):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
        return None, reason, pending_pid
    return None, reason, None


def read_bounded(binding: Binding, approved_download_hosts, access_token: str):
    """Use only with reviewed in-process credentials and a verified binding.

    Do not print/persist the token, private observation or raw worker output.
    On an unconfirmed PID stop and reconcile it before retrying. This function
    has no authentication, retry or scheduling side effects.
    """
    if not sys.platform.startswith("linux"):
        return failed("unsupported_worker_platform")
    try:
        # make_get constructs only a restricted callback here; no I/O.
        make_get(binding, approved_download_hosts, access_token)
        payload = json.dumps({"binding":dataclasses.asdict(binding),
                              "hosts":list(approved_download_hosts),
                              "token":access_token},
                             separators=(",",":")).encode()
        if len(payload) > INPUT_LIMIT:
            return failed("worker_input")
        executable = str(Path(sys.executable).resolve())
        command = [executable, "-E", "-s", "-S", "-B",
                   str(Path(__file__).resolve()), "--worker"]
        out, error, pid = _communicate(command, payload, WORKER_TIMEOUT)
        if error:
            return failed(error, pid)
        import datetime as dt
        return decode(binding, out, now=dt.datetime.now(dt.timezone.utc))
    except Exception:
        return failed("worker_input")


def worker():
    """Internal pipe-only entry point. No credentials on the command line."""
    try:
        if not (stat.S_ISFIFO(os.fstat(0).st_mode) and stat.S_ISFIFO(os.fstat(1).st_mode)):
            return 2
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        raw = sys.stdin.buffer.read(INPUT_LIMIT + 1)
        if not 0 < len(raw) <= INPUT_LIMIT:
            raise ValueError("worker_input")
        d = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
        if set(d) != {"binding","hosts","token"}:
            raise ValueError("worker_input")
        binding = Binding(**d["binding"])
        get = make_get(binding, d["hosts"], d["token"])
        result = capture(binding, get)
        encoded = encode(result)
        if len(encoded) > OUTPUT_LIMIT:
            raise ValueError("worker_output")
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        # No exception, provider data, token or traceback reaches the output.
        sys.stdout.buffer.write(b'{"error":"read_unverified"}')
        sys.stdout.buffer.flush()
        return 0


def self_test():
    import datetime as dt
    from status_readiness import SCOPE, match_publication
    from onedrive_read_candidate import SELECT
    base = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
    cases = 0
    def check(ok):
        nonlocal cases
        assert ok, f"test {cases+1}"
        cases += 1
    for role in ("A","B"):
        b = Binding(role,"fixture-drive","fixture-app","fixture-folder","fixture-file")
        raw = json.dumps({"schema":1,"role":role,"observed_at":base.isoformat(),
                         "uptime_seconds":1,"root_disk_used_pct":20,
                         "root_disk_free_mib":100,"scope":SCOPE,
                         "services":{"observed":True,"units":{"ssh.service":{
                             "LoadState":"loaded","ActiveState":"active","SubState":"running"}}},
                         "g2b_notice":None if role=="A" else {"status":"unobserved"}}).encode()
        fm = {"id":b.file_id,"name":"status.json","file":{},"eTag":"file-tag",
              "size":len(raw),"lastModifiedDateTime":base.isoformat(),
              "parentReference":{"id":b.parent_id,"driveId":b.drive_id}}
        pm = {"id":b.parent_id,"name":"BidServerStatus-"+role,"folder":{},
              "eTag":"folder-tag","parentReference":{"id":b.app_root_id,"driveId":b.drive_id}}
        prefix="/drives/fixture-drive/items/"
        expected=[prefix+"fixture-folder"+SELECT,prefix+"fixture-file"+SELECT,
                  prefix+"fixture-file/content",prefix+"fixture-file"+SELECT,
                  prefix+"fixture-folder"+SELECT]
        calls=[]
        def get(path, **kw):
            i=len(calls); calls.append(path)
            assert path==expected[i]
            value=[pm,fm,raw,fm,pm][i]
            return value if isinstance(value,bytes) else json.dumps(value).encode()
        r=capture(b,get,utcnow=lambda:base,monotonic=lambda:0)
        check(r.assessment.state=="FRESH" and r.observation.raw==raw and calls==expected)
        output=encode(r)
        restored=decode(b,output,now=base)
        check(restored==r and restored.observation.raw==raw)
        # The same observed bytes can be passed to the existing receipt guard.
        receipt=json.dumps({"run_id":"1"*32,"role":role,"sha256":r.assessment.sha256,
                            "started_at":base.isoformat(),"updated_at":base.isoformat(),
                            "state":"upload_readback_ok"}).encode()
        check(match_publication(restored.observation,receipt,role=role,
                                file_id=b.file_id,parent_id=b.parent_id,now=base).state=="MATCHED")
        check(decode(b,output,now=base+dt.timedelta(minutes=20)).assessment.state=="STALE")
        other=Binding("B" if role=="A" else "A",b.drive_id,b.app_root_id,b.parent_id,b.file_id)
        check(decode(other,output,now=base).observation is None)
        calls.clear()
        original_get=get
        def changed(path, **kw):
            value=original_get(path,**kw)
            if len(calls)==4:
                return json.dumps(dict(fm,eTag="changed")).encode()
            return value
        r=capture(b,changed,utcnow=lambda:base,monotonic=lambda:0)
        check(r.observation is None and r.assessment.reason=="item_changed_during_read")
    for invalid in (b"",b"{}",
                    b'{"modified_at":"bad","read_at":"bad","raw_b64":"?"}',
                    b'{"error":"fixture-private-token"}',
                    b'{"error":"read_failed","error":"read_failed"}',
                    b"x"*(OUTPUT_LIMIT+1)):
        r=decode(b,invalid,now=base)
        check(r.observation is None and r.assessment.state=="UNVERIFIED"
              and "fixture-private-token" not in repr(r))
    # Actual OS worker processes, but only local tests; no DNS or HTTP.
    exe=sys.executable
    out,err,pid=_communicate([exe,"-E","-s","-S","-B","-c",
                              "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
                             b"fixture-only",2)
    check(out==b"fixture-only" and err is None and pid is None)
    watched=[]
    def tracked(*args,**kwargs):
        p=subprocess.Popen(*args,**kwargs); watched.append(p); return p
    start=time.monotonic()
    out,err,pid=_communicate([exe,"-E","-s","-S","-B","-c",
                              "import time; time.sleep(15)"],b"",0.25,_popen=tracked)
    check(out is None and err=="worker_deadline" and pid is None
          and watched[0].poll() is not None and time.monotonic()-start<4)
    out,err,pid=_communicate([exe,"-E","-s","-S","-B","-c",
                              "import sys; sys.stderr.write('fixture-private'); sys.exit(9)"],b"",2)
    check(out is None and err=="worker_failed" and pid is None)
    class Unreaped:
        pid=43210
        stdin=None
        stdout=None
        kills=0
        def communicate(self,payload=None,timeout=None):
            raise subprocess.TimeoutExpired("fixture",timeout)
        def poll(self): return None
        def kill(self): self.kills+=1
    stuck=Unreaped()
    out,err,pid=_communicate(["fixture"],b"",0.1,_popen=lambda *a,**k:stuck)
    check(out is None and err=="worker_exit_unconfirmed" and pid==stuck.pid and stuck.kills==1)
    cmd=[exe,"-E","-s","-S","-B",str(Path(__file__).resolve()),"--worker"]
    output,err,pid=_communicate(cmd,b'{"token":"fixture-private"}',2)
    check(err is None and output==b'{"error":"read_unverified"}' and pid is None)
    check(read_bounded(b,(),"bad\ntoken").assessment.state=="UNVERIFIED")
    print(f"{cases}/{cases} isolated checks passed; real local worker timeout/exit, no network")


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        sys.exit(worker())
    elif not sys.argv[1:]:
        self_test()
    else:
        sys.exit(2)
