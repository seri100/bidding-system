"""Isolated cases only. No network, OAuth, real IDs or actual file writes."""
import datetime as dt
import json
import hashlib
from onedrive_read_candidate import Binding, SELECT
from onedrive_put_candidate import replace_status, make_put, content_path
from status_readiness import SCOPE

base = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
now = base + dt.timedelta(minutes=10)

def payload(role="B", stamp=now, **extra):
    obj = {"schema":1,"role":role,"observed_at":stamp.isoformat(),
           "uptime_seconds":123,"root_disk_used_pct":40.0,"root_disk_free_mib":10000,
           "scope":SCOPE,"services":{"observed":True,"units":{"ssh.service":{
               "LoadState":"loaded","ActiveState":"active","SubState":"running"}}},
           "g2b_notice":{"status":"unobserved"} if role=="B" else None}
    obj.update(extra)
    return json.dumps(obj).encode()

def scenario(role="B", current=None, new=None, *, consent=True, resolved=True,
             journal=True, pre=None, put_mode=None, post=None):
    b = Binding(role,"fixture-drive","fixture-app","fixture-folder","fixture-file")
    data = [current if current is not None else payload(role, base)]
    new = new if new is not None else payload(role)
    calls=[]
    changed=[False]
    root="/drives/fixture-drive/items/"
    def folder():
        return {"id":b.parent_id,"name":"BidServerStatus-"+role,"folder":{},
                "eTag":"folder","parentReference":{"id":b.app_root_id,"driveId":b.drive_id}}
    def file():
        return {"id":b.file_id,"name":"status.json","file":{},"size":len(data[0]),
                "eTag":"post" if changed[0] else "pre",
                "lastModifiedDateTime":(now if changed[0] else base).isoformat(),
                "parentReference":{"id":b.parent_id,"driveId":b.drive_id}}
    def get(path,*,timeout,max_bytes):
        calls.append(("get",path))
        if path==root+b.parent_id+SELECT: v=folder()
        elif path==root+b.file_id+SELECT: v=file()
        elif path==root+b.file_id+"/content": v=data[0]
        else: raise AssertionError("unapproved path")
        edit=post if changed[0] else pre
        if edit: v=edit(path,v)
        return v if isinstance(v,bytes) else json.dumps(v).encode()
    def mark(sha):
        calls.append(("mark",sha))
        return journal
    def put(path,p,*,timeout):
        calls.append(("put",path))
        assert path==content_path(b) and p==new and timeout==10
        assert calls[-2]==("mark",hashlib.sha256(p).hexdigest())
        if put_mode=="timeout": raise TimeoutError("fixture secret")
        changed[0]=True; data[0]=p if put_mode!="stale" else payload(role,base)
        v={"id":b.file_id,"name":"status.json","size":len(p)}
        if put_mode=="wrong_id":v["id"]="wrong"
        if put_mode=="wrong_parent":v["parentReference"]={"id":"outside","driveId":b.drive_id}
        if put_mode=="redirect":raise ValueError("unexpected redirect")
        if put_mode=="bad_json":return b"not json"
        return json.dumps(v).encode()
    r=replace_status(b,new,get,put,mark,authorization_verified=consent,
                     previous_resolved=resolved,utcnow=lambda:now)
    return r,calls

def replace_field(name,value):
    def edit(path,v):
        if isinstance(v,dict) and v.get("name")=="status.json":
            v[name]=value
        return v
    return edit

n=0
def check(ok):
    global n
    n+=1
    assert ok,f"case {n}"

for role in ("A","B"):
    r,c=scenario(role);check(r.state=="upload_readback_ok" and r.attempted and sum(x[0]=="put" for x in c)==1)
for kw in ({"consent":False},{"resolved":False},{"new":payload("A")},
           {"new":payload(stamp=base-dt.timedelta(minutes=25))},
           {"new":payload(token="do not upload")},{"new":b"{}"},{"new":b"x"*131073}):
    r,c=scenario(**kw);check(r.state=="blocked" and not r.attempted and not c)
r,c=scenario(journal=False);check(r.reason=="attempt_not_journaled" and not any(x[0]=="put" for x in c))
r,c=scenario(current=payload(stamp=now));check(r.state=="blocked" and not r.attempted and not any(x[0]=="put" for x in c))
for k,v in (("id","outside"),("name","other.json"),("parentReference",{"id":"other","driveId":"fixture-drive"}),
            ("shared",{}),("folder",{}),("remoteItem",{}),("deleted",{})):
    r,c=scenario(pre=replace_field(k,v));check(r.state=="blocked" and not r.attempted and not any(x[0]=="put" for x in c))
for mode in ("timeout","wrong_id","wrong_parent","redirect","bad_json"):
    r,c=scenario(put_mode=mode);check(r.state=="upload_unverified" and r.attempted and sum(x[0]=="put" for x in c)==1)
r,c=scenario(put_mode="stale");check(r.state=="readback_unverified" and r.attempted and sum(x[0]=="put" for x in c)==1)
r,c=scenario(post=replace_field("shared",{}));check(r.state=="readback_unverified" and r.attempted)
b=Binding("B","fixture-drive","fixture-app","fixture-folder","fixture-file")
calls=[]
def once(path,token,raw,**kw):
    calls.append((path,raw));return b"{}"
p=make_put(b,"fictional-token",_once=once)
check(p(content_path(b),b"{}",timeout=5)==b"{}" and len(calls)==1)
for path,raw,t in [("/me/drive/root:/other:/content",b"{}",5),(content_path(b),b"",5),
                   (content_path(b),b"x"*131073,5),(content_path(b),b"{}",11)]:
    try:p(path,raw,timeout=t);ok=False
    except ValueError:ok=True
    check(ok and len(calls)==1)
try:make_put(b,"invalid token");ok=False
except ValueError:ok=True
check(ok)
print(f"{n}/{n} isolated Graph writer tests passed; no network calls")
