#!/usr/bin/env python3
"""Execution evidence only; never marks procurement integrity PASS."""
import datetime, json, os, pathlib, sys, tempfile
phase, agency = sys.argv[1:]
assert agency in {"d2b","nr","kepco","road","water"}
assert phase in {"begin","skip","finish"}
root=pathlib.Path("/home/bidadmin/bid-sync/outbox/data")
root.mkdir(parents=True,exist_ok=True)
p=root/f"B_EXECUTION_STATE_{agency}.json"
try: old=json.loads(p.read_text())
except (OSError, ValueError): old={}
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
inv=os.environ.get("INVOCATION_ID","")
if phase=="begin":
    d={"agency":agency,"execution":"running","started_at":now,"invocation_id":inv,"integrity":"UNVERIFIED","previous_execution":old.get("execution"),"previous_finished_at":old.get("finished_at"),"consecutive_failures":old.get("consecutive_failures",0)}
elif phase=="skip":
    if not inv or old.get("invocation_id")!=inv or old.get("execution")!="running": sys.exit(0)
    d={**old,"execution":"skipped","skip_reason":"agency lock already held"}
else:
    result=os.environ.get("SERVICE_RESULT","unknown")
    d={**old,"agency":agency,"execution":"skipped" if result=="success" and old.get("execution")=="skipped" else ("success" if result=="success" else "failed"),"service_result":result,"exit_code":os.environ.get("EXIT_CODE",""),"exit_status":os.environ.get("EXIT_STATUS",""),"finished_at":now,"invocation_id":inv,"integrity":"UNVERIFIED","consecutive_failures":int(old.get("consecutive_failures",0)) if result=="success" and old.get("execution")=="skipped" else (0 if result=="success" else int(old.get("consecutive_failures",0))+1)}
fd,name=tempfile.mkstemp(prefix="."+p.name+".",dir=root)
try:
    with os.fdopen(fd,"w") as f:
        json.dump(d,f,ensure_ascii=False,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(name,p)
finally:
    if os.path.exists(name): os.unlink(name)
