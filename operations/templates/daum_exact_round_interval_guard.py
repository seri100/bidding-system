"""Apply/test a narrow exact-notice + exact-deadline calendar reconciliation.
Use on a compatible source copy first, with the collector idle and its existing
cross-writer lock respected. Does not reopen already-seen notices or query the
procurement API. Production event backups remain private.
"""
import argparse
import ast
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

OLD_BLOCK = "\n# DAUM_EXACT_ROUND_INTERVAL_GUARD_V1\nclass OwnCalendarConflict(RuntimeError):\n    \"\"\"Same identified notice and interval, but correction needs review.\"\"\"\n\n\ndef _own_notice_interval(event):\n    # Require a labeled, explicit round and an actual bidding deadline.\n    # Never use a default round or the builder's fallback date as evidence.\n    from datetime import datetime, timezone, timedelta\n    import re\n    desc = str(event.get(\"description\") or \"\").replace(\"\\\\n\", \"\\n\")\n    key = re.search(r\"(?m)^\\s*공고번호\\s*[:：]\\s*(R\\d{2}BK\\d+)\\s*[-–—]\\s*(\\d{3})\\s*$\", desc, re.I)\n    due = re.search(r\"(?m)^\\s*투찰마감일\\s*[:：]\\s*(.+?)\\s*$\", desc)\n    if not key or not due:\n        return None\n    kst = timezone(timedelta(hours=9))\n\n    def instant(info):\n        if not isinstance(info, dict) or not info.get(\"dateTime\"):\n            return None\n        try:\n            value = datetime.fromisoformat(str(info[\"dateTime\"]).replace(\"Z\", \"+00:00\"))\n            if value.tzinfo is None:\n                if info.get(\"timeZone\") != \"Asia/Seoul\":\n                    return None\n                value = value.replace(tzinfo=kst)\n            return value.astimezone(timezone.utc)\n        except (ValueError, TypeError):\n            return None\n\n    try:\n        deadline = parse_datetime(due.group(1))\n    except (ValueError, TypeError):\n        return None\n    start, end = instant(event.get(\"start\")), instant(event.get(\"end\"))\n    if deadline is None or not start or not end or end <= start:\n        return None\n    if deadline.tzinfo is None:\n        deadline = deadline.replace(tzinfo=kst)\n    if deadline.astimezone(timezone.utc) != start:\n        return None\n    return key.group(1).upper(), key.group(2), start, end\n\n\ndef _own_explicit_correction(event):\n    import re\n    # Only explicit isolated markers, not words inside a project name.\n    return bool(re.search(r\"(?:^|[\\[(:,]|\\b\\d{1,2}:\\d{2})\\s*(?:정정|변경)(?:\\s*공고)?\\s*(?=$|[\\]),:])\",\n                          str(event.get(\"summary\") or \"\")))\n\n\ndef _own_correction_backup(old, new):\n    import json, os, tempfile\n    from pathlib import Path\n    directory = Path(__file__).resolve().parent / \"state\" / \"calendar_correction_history\"\n    directory.mkdir(mode=0o700, parents=True, exist_ok=True)\n    os.chmod(str(directory), 0o700)\n    fd, name = tempfile.mkstemp(prefix=\"correction_\", suffix=\".json\", dir=str(directory))\n    with os.fdopen(fd, \"w\", encoding=\"utf-8\") as stream:\n        json.dump({\"before\": old, \"candidate\": new}, stream, ensure_ascii=False)\n        stream.flush()\n        os.fsync(stream.fileno())\n\n\ndef _own_round_interval_guard(service, event, identity, find_events):\n    signature = _own_notice_interval(event)\n    if signature is None or signature[:2] != identity:\n        return False, None\n    own = find_events(service, GCAL_CALENDAR_ID, identity)\n    matches = [e for e in own if _own_notice_interval(e) == signature]\n    if not matches:\n        # Different interval or unproven date: leave the existing flow alone.\n        return False, None\n    if len(matches) != 1 or len(own) != 1:\n        raise OwnCalendarConflict(\"multiple or ambiguous own calendar matches\")\n    old = matches[0]\n    if not old.get(\"id\"):\n        raise OwnCalendarConflict(\"own calendar event has no identity\")\n    content = lambda e: (str(e.get(\"summary\") or \"\"), str(e.get(\"description\") or \"\").replace(\"\\\\n\", \"\\n\"))\n    if content(old) == content(event):\n        log(\"[SKIP_DAUM_EXACT_ROUND_INTERVAL]\")\n        return True, None\n    old_correction, new_correction = _own_explicit_correction(old), _own_explicit_correction(event)\n    if old_correction and not new_correction:\n        log(\"[SKIP_DAUM_ORIGINAL_AFTER_CORRECTION]\")\n        return True, None\n    if new_correction and not old_correction:\n        # Update only title and details; the verified interval, reminders and\n        # existing event identity stay the same. Keep a private before image.\n        _own_correction_backup(old, event)\n        request = service.events().patch(calendarId=GCAL_CALENDAR_ID, eventId=old[\"id\"],\n                                         body={\"summary\": event[\"summary\"], \"description\": event[\"description\"]})\n        # Optimistic concurrency if a calendar client changed the event.\n        if old.get(\"etag\"):\n            request.headers[\"If-Match\"] = old[\"etag\"]\n        updated = request.execute()\n        if updated.get(\"id\") != old[\"id\"] or _own_notice_interval(updated) != signature or content(updated) != content(event):\n            raise OwnCalendarConflict(\"correction write could not be verified\")\n        log(\"[DAUM_EXACT_ROUND_CORRECTION_UPDATED]\")\n        return True, updated\n    # Do not insert or discard an unproven conflicting correction as seen.\n    raise OwnCalendarConflict(\"same notice and deadline has differing contents\")\n\n"
BLOCK = "\n# DAUM_EXACT_ROUND_INTERVAL_GUARD_V2\nclass OwnCalendarConflict(RuntimeError):\n    \"\"\"Same identified notice and interval, but correction needs review.\"\"\"\n\n\ndef _own_notice_interval(event):\n    # Require a labeled, explicit round and an actual bidding deadline.\n    # Never use a default round or the builder's fallback date as evidence.\n    from datetime import datetime, timezone, timedelta\n    import re\n    desc = str(event.get(\"description\") or \"\").replace(\"\\\\n\", \"\\n\")\n    key = re.search(r\"(?m)^\\s*공고번호\\s*[:：]\\s*(R\\d{2}BK\\d+)\\s*[-–—]\\s*(\\d{3})\\s*$\", desc, re.I)\n    due = re.search(r\"(?m)^\\s*투찰마감일\\s*[:：]\\s*(.+?)\\s*$\", desc)\n    if not key or not due:\n        return None\n    kst = timezone(timedelta(hours=9))\n\n    def instant(info):\n        if not isinstance(info, dict) or not info.get(\"dateTime\"):\n            return None\n        try:\n            value = datetime.fromisoformat(str(info[\"dateTime\"]).replace(\"Z\", \"+00:00\"))\n            if value.tzinfo is None:\n                if info.get(\"timeZone\") != \"Asia/Seoul\":\n                    return None\n                value = value.replace(tzinfo=kst)\n            return value.astimezone(timezone.utc)\n        except (ValueError, TypeError):\n            return None\n\n    try:\n        deadline = parse_datetime(due.group(1))\n    except (ValueError, TypeError):\n        return None\n    start, end = instant(event.get(\"start\")), instant(event.get(\"end\"))\n    if deadline is None or not start or not end or end <= start:\n        return None\n    if deadline.tzinfo is None:\n        deadline = deadline.replace(tzinfo=kst)\n    if deadline.astimezone(timezone.utc) != start:\n        return None\n    return key.group(1).upper(), key.group(2), start, end\n\n\ndef _own_explicit_correction(event):\n    import re\n    # Only explicit isolated markers, not words inside a project name.\n    return bool(re.search(r\"(?:^|[\\[(:,]|\\b\\d{1,2}:\\d{2})\\s*(?:정정|변경)(?:\\s*공고)?\\s*(?=$|[\\]),:])\",\n                          str(event.get(\"summary\") or \"\")))\n\n\ndef _own_correction_backup(old, new):\n    import json, os, tempfile\n    from pathlib import Path\n    directory = Path(__file__).resolve().parent / \"state\" / \"calendar_correction_history\"\n    directory.mkdir(mode=0o700, parents=True, exist_ok=True)\n    os.chmod(str(directory), 0o700)\n    fd, name = tempfile.mkstemp(prefix=\"correction_\", suffix=\".json\", dir=str(directory))\n    with os.fdopen(fd, \"w\", encoding=\"utf-8\") as stream:\n        json.dump({\"before\": old, \"candidate\": new}, stream, ensure_ascii=False)\n        stream.flush()\n        os.fsync(stream.fileno())\n\n\ndef _own_round_interval_guard(service, event, identity, find_events):\n    signature = _own_notice_interval(event)\n    if signature is None or signature[:2] != identity:\n        return False, None\n    own = find_events(service, GCAL_CALENDAR_ID, identity)\n    matches = [e for e in own if _own_notice_interval(e) == signature]\n    if not matches:\n        # Different interval or unproven date: leave the existing flow alone.\n        return False, None\n    # Preserve the pre-existing cross-calendar ambiguity/priority check\n    # before an own-calendar result can bypass the legacy insert path.\n    if exists_bid_in_cross_calendars(service, _extract_bid_no_from_event(event)):\n        return True, None\n    if len(matches) != 1 or len(own) != 1:\n        raise OwnCalendarConflict(\"multiple or ambiguous own calendar matches\")\n    old = matches[0]\n    if not old.get(\"id\"):\n        raise OwnCalendarConflict(\"own calendar event has no identity\")\n    content = lambda e: (str(e.get(\"summary\") or \"\"), str(e.get(\"description\") or \"\").replace(\"\\\\n\", \"\\n\"))\n    if content(old) == content(event):\n        log(\"[SKIP_DAUM_EXACT_ROUND_INTERVAL]\")\n        return True, None\n    old_correction, new_correction = _own_explicit_correction(old), _own_explicit_correction(event)\n    if old_correction and not new_correction:\n        log(\"[SKIP_DAUM_ORIGINAL_AFTER_CORRECTION]\")\n        return True, None\n    if new_correction and not old_correction:\n        # Update only title and details; the verified interval, reminders and\n        # existing event identity stay the same. Keep a private before image.\n        if not old.get(\"etag\"):\n            raise OwnCalendarConflict(\"missing calendar event etag\")\n        _own_correction_backup(old, event)\n        request = service.events().patch(calendarId=GCAL_CALENDAR_ID, eventId=old[\"id\"],\n                                         body={\"summary\": event[\"summary\"], \"description\": event[\"description\"]})\n        # Optimistic concurrency if a calendar client changed the event.\n        request.headers[\"If-Match\"] = old[\"etag\"]\n        updated = request.execute()\n        if updated.get(\"id\") != old[\"id\"] or _own_notice_interval(updated) != signature or content(updated) != content(event):\n            raise OwnCalendarConflict(\"correction write could not be verified\")\n        log(\"[DAUM_EXACT_ROUND_CORRECTION_UPDATED]\")\n        return True, updated\n    # Do not insert or discard an unproven conflicting correction as seen.\n    raise OwnCalendarConflict(\"same notice and deadline has differing contents\")\n\n"

def patched(source):
    if "DAUM_EXACT_ROUND_INTERVAL_GUARD_V2" in source:
        return source
    if "DAUM_EXACT_ROUND_INTERVAL_GUARD_V1" in source:
        assert source.count(OLD_BLOCK) == 1
        result=source.replace(OLD_BLOCK,BLOCK,1)
        compile(result,"<upgrade>","exec")
        return result
    anchor = "def insert_event(service, event):"
    fallback = "        return _insert_event_unlocked(service, event)"
    assert source.count(anchor) == source.count(fallback) == 1
    source = source.replace(anchor, BLOCK + "\n" + anchor, 1)
    source = source.replace(fallback, """        if identity:
            handled, result = _own_round_interval_guard(service, event, identity, find_events)
            if handled:
                return result
""" + fallback, 1)
    tree = ast.parse(source)
    matches = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)
               and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name)
               and n.value.func.id == "insert_event"]
    assert len(matches) == 1
    n = matches[0]
    lines = source.splitlines(True)
    start = n.lineno - 1
    # The closing parenthesis may be after the last argument line on Python 3.7.
    end = start
    balance = 0
    while end < len(lines):
        balance += lines[end].count("(") - lines[end].count(")")
        end += 1
        if balance == 0:
            break
    indent = re.match(r"^\s*", lines[start]).group()
    assert lines[start].strip().startswith("result = insert_event(")
    replacement = (indent + "try:\n" +
                   "".join(("    " + l if l.strip() else l) for l in lines[start:end]) +
                   indent + "except OwnCalendarConflict:\n" +
                   indent + '    excel_rows[-1]["status"] = "CALENDAR_REVIEW"\n' +
                   indent + '    log("[DAUM_CALENDAR_REVIEW] same notice interval conflict; kept for review")\n' +
                   indent + "    continue\n")
    lines[start:end] = [replacement]
    result = "".join(lines)
    compile(result, "<patched>", "exec")
    return result


def isolated(source):
    # Extract only pure/guard functions: never import operational modules at test time.
    names = {"parse_datetime", "_own_notice_interval", "_own_explicit_correction",
             "OwnCalendarConflict", "_own_round_interval_guard", "insert_event"}
    nodes = [n for n in ast.parse(source).body if getattr(n, "name", None) in names]
    assert {n.name for n in nodes} == names
    kwargs = {"body": nodes}
    if "type_ignores" in ast.Module._fields:
        kwargs["type_ignores"] = []
    env = {"datetime": datetime, "re": re, "GCAL_CALENDAR_ID": "SELF", "log": lambda *a: None}
    exec(compile(ast.Module(**kwargs), "<isolated>", "exec"), env)
    return env


def exercise(source, historical=None):
    import copy
    from types import SimpleNamespace
    env = isolated(source)
    identity = ("R99BK12345678", "001")
    def event(title="공사", round_="001", start="2027-01-05T10:00:00", end="2027-01-05T10:30:00",
              due="2027-01-05 10:00", with_round=True):
        key = identity[0]+("-"+round_ if with_round else "")
        return dict(id="event1", etag="etag1", summary=title,
                    description="공고번호 : "+key+"\n투찰마감일 : "+due,
                    start={"dateTime":start,"timeZone":"Asia/Seoul"},
                    end={"dateTime":end,"timeZone":"Asia/Seoul"}, reminders={"useDefault":False})
    class Fake:
        def __init__(self, old):
            self.old=old; self.writes=[]; self.backups=[]; self.headers={}
        def events(self): return self
        def patch(self, **kw):
            self.kw=kw; self.writes.append(kw); return self
        def execute(self):
            out=copy.deepcopy(self.old);out.update(self.kw["body"]);return out
    def run(old, new, prior=None, expected="skip", ident=identity):
        f=Fake(old)
        env["_own_correction_backup"]=lambda a,b:f.backups.append((a,b))
        env["_extract_bid_no_from_event"]=lambda e: ident[0]+"-"+ident[1]
        env["exists_bid_in_cross_calendars"]=lambda *a: False
        finder=lambda *args: prior if prior is not None else [old]
        try:
            handled,result=env["_own_round_interval_guard"](f,new,ident,finder)
        except env["OwnCalendarConflict"]:
            assert expected=="conflict" and not f.writes
            return
        if expected=="pass": assert not handled and not f.writes
        if expected=="skip": assert handled and result is None and not f.writes
        if expected=="patch":
            assert handled and result["id"]==old["id"] and len(f.writes)==len(f.backups)==1
            assert set(f.writes[0]["body"])=={"summary","description"}
            assert result["start"]==old["start"] and result["end"]==old["end"] and result["reminders"]==old["reminders"]
            if old.get("etag"): assert f.headers["If-Match"]==old["etag"]
    base=event()
    corrected=event("공사 (정정공고)")
    aware=event(start="2027-01-05T10:00:00+09:00",end="2027-01-05T10:30:00+09:00")
    run(aware,base)
    run(base,corrected,expected="patch")
    run(corrected,base)
    run(base,event("공사 수정"),expected="conflict")
    run(corrected,event("공사 (변경공고)"),expected="conflict")
    run(base,base,prior=[base,copy.deepcopy(base)],expected="conflict")
    run(base,event(round_="002"),expected="pass")
    run(base,event(with_round=False),expected="pass")
    run(base,event(start="2027-01-05T11:00:00",end="2027-01-05T11:30:00"),expected="pass")
    run(base,event(start="2027-01-06T10:00:00",end="2027-01-06T10:30:00",due="2027-01-06 10:00"),expected="pass")
    run(base,event(due=""),expected="pass")
    run(base,base,prior=[],expected="pass")
    run(base,event("시설 변경 공사"),expected="conflict")
    assert not env["_own_explicit_correction"](event("시설 변경 공사"))
    without_etag=copy.deepcopy(base);without_etag.pop("etag")
    run(without_etag,corrected,expected="conflict")
    f=Fake(base)
    env["exists_bid_in_cross_calendars"]=lambda *a: True
    assert env["_own_round_interval_guard"](f,corrected,identity,lambda *a:[base])==(True,None)
    assert not f.writes
    def ambiguous_cross(*args):raise RuntimeError("ambiguous cross-round")
    env["exists_bid_in_cross_calendars"]=ambiguous_cross
    try:
        env["_own_round_interval_guard"](f,corrected,identity,lambda *a:[base])
        raise AssertionError("legacy ambiguity check not respected")
    except RuntimeError as e:
        assert str(e)=="ambiguous cross-round" and not f.writes
    # Exercise actual insert wrapper without network: cross-priority must precede own check.
    import contextlib, sys, types
    calls=[]
    module=types.ModuleType("g2b_calendar_priority")
    module.notice_sync_lock=contextlib.nullcontext
    module.notice_identity=lambda e:identity
    module.find_events=lambda service, calendar, key:(calls.append(calendar) or [base])
    oldmod=sys.modules.get("g2b_calendar_priority")
    sys.modules["g2b_calendar_priority"]=module
    oldpath=list(sys.path)
    try:
        env["CROSS_CHECK_CALENDAR_IDS"]=["PRIMARY"]
        env["_insert_event_unlocked"]=lambda *a: (_ for _ in ()).throw(AssertionError("unexpected insert"))
        assert env["insert_event"](Fake(base),base) is None and calls==["PRIMARY"]
    finally:
        sys.path[:]=oldpath
        if oldmod is None:sys.modules.pop("g2b_calendar_priority",None)
        else:sys.modules["g2b_calendar_priority"]=oldmod
    if historical:
        old,new=historical
        sig=env["_own_notice_interval"](old)
        assert sig is not None and sig==env["_own_notice_interval"](new)
        assert not env["_own_explicit_correction"](old) and env["_own_explicit_correction"](new)
        run(old,new,expected="patch",ident=sig[:2])
        run(new,old,expected="skip",ident=sig[:2])
    assert patched(source)==source
    print("synthetic guard checks=17; historical replay="+str(bool(historical))+"; idempotence=OK")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--apply",action="store_true")
    p.add_argument("--historical-backup",type=Path,help="Optional private two-event proof JSON; never publish.")
    a=p.parse_args()
    original=a.source.read_text(encoding="utf-8")
    updated=patched(original)
    historical=None
    if a.historical_backup:
        import json
        historical=sorted(json.loads(a.historical_backup.read_text())["secondary"],key=lambda e:e["created"])
    exercise(updated,historical)
    if a.apply and updated!=original:
        backup=a.source.with_name(a.source.name+".bak_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_exact_round_interval")
        shutil.copy2(str(a.source),str(backup))
        os.chmod(str(backup),0o600)
        fd,tmp=tempfile.mkstemp(prefix=".calendar_patch_",dir=str(a.source.parent))
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                f.write(updated)
                f.flush(); os.fsync(f.fileno())
            os.chmod(tmp,a.source.stat().st_mode & 0o777)
            os.replace(tmp,str(a.source))
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        print("APPLIED; private backup made")
    else: print("no production write")


if __name__ == "__main__":
    main()
