#!/usr/bin/env python3
"""Staged GET-only HTTPS transport for onedrive_read_candidate.bound_read.

This module does not acquire, refresh, log or persist tokens, register apps,
discover items or send writes. Supply a bearer token only in memory from an
independently approved personal OneDrive app-folder OAuth reader after actual
consent, account, ownership, privacy and pinned IDs have been verified. This
module cannot prove those preconditions.

Download redirects are limited to exactly reviewed HTTPS hosts of the
documented *.files.1drv.com form, not wildcard destinations or a new domain
discovered at runtime. New hosts remain blocked until independently reviewed.
Microsoft Graph documents that the redirect URL is short-lived,
preauthenticated and needs no Authorization header:
https://learn.microsoft.com/en-us/graph/api/driveitem-get-content?view=graph-rest-1.0

Only the selected role folder and selected status file are read. No retries,
auth prompt, scope expansion, app-root creation, directory enumeration,
conditional cached responses or redirects from metadata. No live tests are
included. The caller must additionally use a process-level timeout; socket
timeouts and monotonic checks alone cannot bound all DNS or system stalls.
"""
from __future__ import annotations

import http.client
import math
import re
import ssl
import time
from urllib.parse import quote, urlsplit

from onedrive_read_candidate import Binding, ID_RE, SELECT, META_LIMIT
from status_readiness import MAX_BYTES

GRAPH = "graph.microsoft.com"
DOWNLOAD_RE = re.compile(r"(?:[a-z0-9-]+\.)+files\.1drv\.com")
TOKEN_RE = re.compile(r"[A-Za-z0-9._~+/=-]{1,32768}")
BODY_CHUNK = 16384


class ReadFailed(RuntimeError):
    """Only constant, nonsecret error messages."""


def require(ok, reason):
    if not ok:
        raise ReadFailed(reason)


def remaining(deadline, clock):
    left = deadline - clock()
    require(left > 0, "deadline")
    return left


def header_list(headers, name):
    return [v.strip() for k, v in headers if k.lower() == name.lower()]


def success_body(response, connection, limit, deadline, clock):
    headers = response.getheaders()
    enc = header_list(headers, "Content-Encoding")
    require(not enc or enc == ["identity"], "encoding")
    require(not header_list(headers, "Content-Range"), "partial_content")
    lengths = header_list(headers, "Content-Length")
    transfer = header_list(headers, "Transfer-Encoding")
    require(not transfer or (transfer == ["chunked"] and not lengths), "transfer_encoding")
    require(len(lengths) <= 1, "length_header")
    if lengths:
        require(re.fullmatch(r"[0-9]{1,10}", lengths[0]) is not None, "length_header")
        declared = int(lengths[0])
        require(0 < declared <= limit, "body_size")
    else:
        declared = None
    result = bytearray()
    while True:
        left = remaining(deadline, clock)
        # On connections closed by the peer after headers, the response may
        # retain the original socket timeout. The external wall limit is
        # required in addition to this best-effort I/O deadline.
        if connection.sock is not None:
            connection.sock.settimeout(left)
        chunk = response.read1(min(BODY_CHUNK, limit + 1 - len(result)))
        remaining(deadline, clock)
        require(isinstance(chunk, bytes), "body_format")
        if not chunk:
            break
        result.extend(chunk)
        require(len(result) <= limit, "body_size")
    require(bool(result) and (declared is None or len(result) == declared), "body_size")
    return bytes(result)


def _https_get_once(host, target, headers, *, deadline, limit, clock):
    """One TLS-verified direct request; http.client has no automatic redirects."""
    conn = None
    response = None
    try:
        conn = http.client.HTTPSConnection(
            host, port=443, timeout=remaining(deadline, clock),
            context=ssl.create_default_context())
        conn.set_debuglevel(0)
        conn.request("GET", target, headers=headers)
        remaining(deadline, clock)
        if conn.sock is not None:
            conn.sock.settimeout(remaining(deadline, clock))
        response = conn.getresponse()
        remaining(deadline, clock)
        if response.status == 302:
            locations = header_list(response.getheaders(), "Location")
            require(len(locations) == 1, "redirect_location")
            # Do not read a redirect or error body, and do not export headers.
            return 302, locations[0], None
        require(response.status == 200, "http_status")
        body = success_body(response, conn, limit, deadline, clock)
        return 200, None, body
    except ReadFailed:
        raise
    except Exception:
        # Exceptions may embed the request URL, a provider body or secrets.
        raise ReadFailed("transport") from None
    finally:
        # Never expose cleanup exception details either.
        for resource in (response, conn):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass


def redirect_target(location, approved_hosts):
    require(isinstance(location, str) and 0 < len(location) <= 8192
            and all(33 <= ord(c) <= 126 for c in location)
            and "\\" not in location and "#" not in location, "redirect_location")
    try:
        u = urlsplit(location)
        require(u.scheme == "https" and u.hostname is not None
                and u.netloc.lower() == u.hostname.lower()
                and u.username is None and u.password is None and u.port is None
                and not u.fragment, "redirect_origin")
        host = u.hostname.lower()
        require(DOWNLOAD_RE.fullmatch(host) is not None and host in approved_hosts,
                "redirect_host")
        require(u.path.startswith("/") and not u.path.startswith("//"), "redirect_path")
        return host, u.path + ("?" + u.query if u.query else "")
    except (ValueError, UnicodeError):
        raise ReadFailed("redirect_location") from None


def make_get(binding: Binding, approved_download_hosts, access_token: str, *,
             _once=_https_get_once, _clock=time.monotonic):
    """Return a restricted callback; do not print or serialize its closure.

    _once/_clock exist solely for isolated tests. Production activation must
    use the default verified TLS path, an external hard process deadline,
    existing approved credentials and no live test until the binding is ready.
    """
    ids = (binding.drive_id, binding.app_root_id, binding.parent_id, binding.file_id)
    require(binding.role in ("A", "B")
            and all(isinstance(x, str) and ID_RE.fullmatch(x)
                    and x not in (".", "..") for x in ids)
            and len(set(ids[1:])) == 3, "binding")
    require(isinstance(access_token, str) and TOKEN_RE.fullmatch(access_token) is not None,
            "credential_format")
    require(isinstance(approved_download_hosts, (list, tuple, set, frozenset))
            and len(approved_download_hosts) <= 8, "approved_hosts")
    require(all(isinstance(h, str) and DOWNLOAD_RE.fullmatch(h) is not None
                for h in approved_download_hosts), "approved_hosts")
    hosts = frozenset(approved_download_hosts)
    root = "/drives/" + quote(binding.drive_id, safe="") + "/items/"
    file = root + quote(binding.file_id, safe="")
    folder = root + quote(binding.parent_id, safe="")
    metadata = {file + SELECT, folder + SELECT}
    content = file + "/content"

    def get(path, *, timeout, max_bytes):
        require(isinstance(path, str) and (path in metadata or path == content), "path")
        require(type(timeout) in (int, float) and math.isfinite(timeout)
                and 0 < timeout <= 10, "timeout")
        cap = MAX_BYTES if path == content else META_LIMIT
        require(type(max_bytes) is int and 0 < max_bytes <= cap, "body_size")
        deadline = _clock() + timeout
        headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache",
                   "Connection": "close"}
        # Bearer header constructed only for Graph, never for the redirected
        # request. No session/cookie jar/proxy/automatic redirect mechanism.
        try:
            status, location, body = _once(
                GRAPH, "/v1.0" + path,
                {**headers, "Authorization": "Bearer " + access_token},
                deadline=deadline, limit=max_bytes, clock=_clock)
            remaining(deadline, _clock)
            if status == 302:
                require(path == content, "metadata_redirect")
                host, target = redirect_target(location, hosts)
                status, _, body = _once(host, target, dict(headers),
                                        deadline=deadline, limit=max_bytes, clock=_clock)
                remaining(deadline, _clock)
            require(status == 200, "http_status")
            require(isinstance(body, bytes) and 0 < len(body) <= max_bytes, "body_size")
            return body
        except ReadFailed:
            raise
        except Exception:
            raise ReadFailed("transport") from None

    return get


def self_test():
    # No real account, network connection, authorization or provider URL.
    b = Binding("B", "fixture-drive", "fixture-app", "fixture-folder", "fixture-file")
    base = "/drives/fixture-drive/items/"
    m = base + "fixture-folder" + SELECT
    c = base + "fixture-file/content"
    host = "fixture.files.1drv.com"
    redirect = "https://" + host + "/fictional?opaque=fixture"
    token = "fixture-token"
    cases = 0

    def check(ok):
        nonlocal cases
        assert ok, f"case {cases+1}"
        cases += 1

    def attempt(replies, path=c, *, allowed=(host,), timeout=8, maximum=64,
                supplied=token, clock_values=None):
        calls = []
        times = iter(clock_values or [0]*32)
        def once(h, target, headers, **kw):
            i = len(calls)
            calls.append((h, target, headers, kw["deadline"], kw["limit"]))
            r = replies[i]
            if isinstance(r, Exception):
                raise r
            return r
        try:
            get = make_get(b, allowed, supplied, _once=once, _clock=lambda:next(times))
            return get(path, timeout=timeout, max_bytes=maximum), calls, None
        except ReadFailed as err:
            return None, calls, str(err)

    data,calls,err = attempt([(200,None,b"{}")],m)
    check(data == b"{}" and not err and len(calls)==1)
    check(calls[0][0:2] == (GRAPH,"/v1.0"+m)
          and calls[0][2]["Authorization"] == "Bearer "+token)
    data,calls,err = attempt([(302,redirect,None),(200,None,b"xyz")])
    check(data == b"xyz" and len(calls)==2 and not err)
    check(calls[1][0:2] == (host,"/fictional?opaque=fixture")
          and not {"authorization","cookie","referer"} & {k.lower() for k in calls[1][2]})
    check(calls[0][3:] == calls[1][3:])
    check(attempt([(302,redirect,None)],m)[2] == "metadata_redirect")
    check(attempt([(302,redirect,None),(302,redirect,None)])[2] == "http_status")
    for location in ("http://"+host+"/a", "https://other.files.1drv.com/a",
                     "https://"+host+".example.org/a", "https://"+host+":443/a",
                     "https://user@"+host+"/a", "https://"+host+"/a#frag",
                     "https://"+host+"//a", "https://"+host+"/a b",
                     "https://"+host+"/a\\b", "/relative", "https://127.0.0.1/a",
                     "https://graph.microsoft.com/a", None):
        data,calls,err=attempt([(302,location,None)])
        check(data is None and len(calls)==1 and err is not None)
    check(attempt([(302,redirect,None)],allowed=())[2] == "redirect_host")
    for path in ("/me/drive/special/approot", base+"other/content",
                 base+"fixture-file/content?format=pdf", "https://"+host,
                 base+"fixture-folder/children", base+"fixture-folder/content"):
        _,calls,err=attempt([],path)
        check(err=="path" and not calls)
    for status in (304,400,401,403,404,429,500,503):
        _,calls,err=attempt([(status,None,b"fixture error")])
        check(err=="http_status" and len(calls)==1)
    check(attempt([(200,None,b"x"*65)])[2]=="body_size")
    check(attempt([(200,None,b"")])[2]=="body_size")
    check(attempt([(200,None,"not bytes")])[2]=="body_size")
    check(attempt([RuntimeError("fixture secret detail")])[2]=="transport")
    check(attempt([(302,redirect,None)],clock_values=[0,9])[2]=="deadline")
    for kwargs in ({"timeout":0},{"timeout":11},{"timeout":float("nan")},
                   {"maximum":MAX_BYTES+1},{"maximum":True},{"supplied":"bad\nheader"},
                   {"allowed":("example.org",)},{"allowed":host}):
        _,calls,err=attempt([],**kwargs)
        check(err is not None and not calls)

    # Exercise the body reader itself with fragmented synthetic bytes.
    class Sock:
        def settimeout(self,t): assert t>0
    class Conn:
        sock = Sock()
    class Response:
        def __init__(self,headers,body):
            self.headers=headers
            self.body=body
        def getheaders(self): return self.headers
        def read1(self,n):
            r,self.body=self.body[:n],self.body[n:]
            return r
    def read(headers, body, limit=64):
        try:
            return success_body(Response(headers,body),Conn(),limit,10,lambda:0)
        except ReadFailed:
            return None
    check(read([("Content-Length","3")],b"abc")==b"abc")
    check(read([("Transfer-Encoding","chunked")],b"abc")==b"abc")
    check(read([], b"abc")==b"abc")
    for headers,body in (([("Content-Length","2")],b"abc"),
                         ([("Content-Length","4")],b"abc"),
                         ([("Content-Length","65")],b"x"),
                         ([("Content-Length","3"),("Content-Length","3")],b"abc"),
                         ([("Content-Encoding","gzip")],b"abc"),
                         ([("Content-Range","bytes 0-1/3")],b"ab"),
                         ([("Transfer-Encoding","chunked"),("Content-Length","3")],b"abc"),
                         ([("Transfer-Encoding","gzip")],b"abc"),
                         ([],b"x"*65),([],b"")):
        check(read(headers,body) is None)
    # Mock the stdlib connection to exercise the TLS request/response wrapper.
    # Restore it in all cases; no sockets or external URLs are opened.
    original = http.client.HTTPSConnection
    wrapper_calls = []
    class WireResponse(Response):
        def __init__(self,status,headers,body):
            super().__init__(headers,body)
            self.status=status
            self.read_count=0
        def read1(self,n):
            self.read_count+=1
            return super().read1(n)
        def close(self): pass
    def wire(status, headers, body):
        wr=WireResponse(status,headers,body)
        class WireConn(Conn):
            def __init__(self,h,port,timeout,context):
                assert h==GRAPH and port==443 and timeout>0
                assert context.check_hostname and context.verify_mode==ssl.CERT_REQUIRED
            def set_debuglevel(self,n): assert n==0
            def request(self,method,target,headers):
                wrapper_calls.append((method,target))
            def getresponse(self): return wr
            def close(self): pass
        try:
            http.client.HTTPSConnection=WireConn
            r=_https_get_once(GRAPH,"/v1.0"+m,{},deadline=10,limit=64,clock=lambda:0)
            return r, wr.read_count, None
        except ReadFailed as e:
            return None, wr.read_count, str(e)
        finally:
            http.client.HTTPSConnection=original
    check(wire(200,[("Content-Length","2")],b"{}")[0]==(200,None,b"{}"))
    check(wrapper_calls[-1]==("GET","/v1.0"+m))
    check(wire(302,[("Location",redirect)],b"ignored")[0:2]==((302,redirect,None),0))
    check(wire(302,[("Location",redirect),("Location",redirect)],b"ignored")[2]=="redirect_location")
    check(wire(429,[],b"ignored")[1:]==(0,"http_status"))

    # Integration with the existing pinned reader and schema validator.
    import datetime as dt
    import hashlib
    import json
    from onedrive_read_candidate import bound_read
    from status_readiness import SCOPE
    now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    for role in ("A", "B"):
        binding = Binding(role,b.drive_id,b.app_root_id,b.parent_id,b.file_id)
        raw = json.dumps({"schema":1,"role":role,"observed_at":now.isoformat(),
                          "uptime_seconds":100,"root_disk_used_pct":40,
                          "root_disk_free_mib":123,"scope":SCOPE,
                          "services":{"observed":True,"units":{"ssh.service":{
                              "LoadState":"loaded","ActiveState":"active","SubState":"running"}}},
                          "g2b_notice":None if role=="A" else {"status":"unobserved"}}).encode()
        fm = json.dumps({"id":binding.file_id,"name":"status.json","file":{},
                         "eTag":"file-tag","size":len(raw),
                         "lastModifiedDateTime":now.isoformat(),
                         "parentReference":{"id":binding.parent_id,"driveId":binding.drive_id}}).encode()
        pm = json.dumps({"id":binding.parent_id,"name":"BidServerStatus-"+role,
                         "folder":{},"eTag":"folder-tag",
                         "parentReference":{"id":binding.app_root_id,"driveId":binding.drive_id}}).encode()
        results = iter([(200,None,pm),(200,None,fm),(302,redirect,None),
                        (200,None,raw),(200,None,fm),(200,None,pm)])
        observed = []
        def integrate(h, target, headers, **kw):
            observed.append((h,target))
            assert ("Authorization" in headers) == (h==GRAPH)
            return next(results)
        get = make_get(binding,(host,),token,_once=integrate,_clock=lambda:0)
        a = bound_read(binding,get,utcnow=lambda:now,monotonic=lambda:0)
        check(a.state=="FRESH" and a.sha256==hashlib.sha256(raw).hexdigest()
              and len(observed)==6 and observed[3][0]==host)
    print(f"{cases}/{cases} synthetic transport checks passed; no network access")


if __name__ == "__main__":
    self_test()
