"""Retain private, exact-round calendar pending evidence during normal runs.

No API calls, no stale-message replay, no history or pending-key deletion.
The existing run lock must be held for --apply. Run without it to test only.
Pending retry uses fresh eligible rows only; cancellation is date-independent.
"""
import argparse
import ast
import datetime
import os
from pathlib import Path
import shutil
import tempfile

MARKER = "GCAL_PENDING_EVIDENCE_V1"
HELPER = r'''
# GCAL_PENDING_EVIDENCE_V1
def _record_gcal_pending_evidence(pending_file, key, row, message=None, logger=None):
    """Keep an immutable, private source observation; never replay this file."""
    import hashlib
    import json
    import os
    import re
    import stat
    import tempfile
    from datetime import datetime
    from pathlib import Path
    if not isinstance(row, dict) or not re.fullmatch(
            r"(?:CANCEL:)?[A-Za-z0-9-]{1,100}", str(key or "")):
        return False
    fields = (
        "공고번호", "공고차수", "차수", "공고명", "공고업종명", "공고업종코드",
        "업종", "업종명", "업무구분", "공고종류", "공고구분", "발주기관",
        "수요기관", "게시일시", "공고게시일시", "공고일시", "시작일시",
        "입찰서접수개시일시", "입찰마감일시", "입찰서마감일시",
        "입찰서접수마감일시", "개찰일시", "협정마감일시", "bidBeginDt",
        "bidClseDt", "추정가격", "추정금액", "amount_str", "기초금액",
        "순공사원가", "A값", "낙찰하한율", "낙찰방법", "낙찰방법세부기준",
        "참가가능지역", "입찰참가가능지역", "지역제한", "지역제한명",
        "대표지역", "local_region", "scope", "공사현장", "공동도급지역",
        "공동도급의무지역", "공동도급지역_추가", "공동도급지역1",
        "공동도급지역2", "공동도급지역3", "공동도급비율", "rgnDutyJntcontrctRt",
        "_source_api", "상세URL", "상세링크",
    )
    raw_fields = (
        "bidNtceNo", "bidNtceOrd", "bidPbancNo", "bidPbancOrd",
        "bidNtceNm", "bidNtceDt", "rgstDt", "bidBeginDt", "bidClseDt",
        "opengDt", "cmmnSpldmdAgrmntClseDt", "ntceKindNm", "bidNtceTypeNm",
        "bsnsDivNm", "mainCnsttyNm", "indstrytyCd", "indstrytyNm",
        "presmptPrce", "asignBdgtAmt", "bssamt", "bsisAmount",
        "bssAmtPurcnstcst", "bssamtPurcnstcst", "bssamtPureCnstwkCost",
        "purcnstcst", "pureCnstwkCost", "AValue", "aValue", "avalue", "aAmt",
        "jntcontrctDutyRgnNm1", "jntcontrctDutyRgnNm2", "jntcontrctDutyRgnNm3",
        "rgnDutyJntcontrctRt", "cnstrtsiteRgnNm", "ntceInsttNm", "dminsttNm",
        "bidNtceDtlUrl", "bidNtceUrl", "bidPrtcptLmtYn", "rgnLmtBidLocplcJdgmBssNm",
    )
    try:
        raw = row.get("원문")
        raw = raw if isinstance(raw, dict) else {}
        payload = {
            "schema": 1, "key": str(key),
            "row": {f: row[f] for f in fields if f in row},
            "initial_response": {f: raw[f] for f in raw_fields if f in raw},
            # Message is the one already constructed by the normal write path,
            # not a newly generated or guessed schedule.
            "calendar_message": message if isinstance(message, str) else None,
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                               default=str, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        directory = Path(pending_file).parent / "gcal_pending_evidence"
        directory.mkdir(mode=0o700, exist_ok=True)
        st = directory.lstat()
        if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid()
                or stat.S_IMODE(st.st_mode) & 0o077):
            raise PermissionError("private directory required")
        dst = directory / (digest + ".json")
        if dst.exists():
            return True
        payload["observed_at"] = datetime.now().isoformat()
        fd, name = tempfile.mkstemp(prefix=".pending-", dir=str(directory))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(payload, out, ensure_ascii=False, sort_keys=True, default=str)
                out.flush()
                os.fsync(out.fileno())
            try:
                # Preserve the first observation even if another writer races.
                os.link(name, str(dst))
            except FileExistsError:
                pass
        finally:
            os.unlink(name)
        if logger:
            logger("[GCAL][PENDING_EVIDENCE_SAVED]")
        return True
    except Exception as exc:
        if logger:
            logger("[GCAL][PENDING_EVIDENCE_ERROR] " + type(exc).__name__)
        # Never alter the existing pending key merely because evidence failed.
        return False

'''

def patch_text(source):
    if MARKER in source:
        return source
    def once(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("unexpected source anchor")
        source = source.replace(old, new, 1)
    once("def main():\n", HELPER + "\ndef main():\n")
    once("            (not args.no_send)\n\n            and gcal_key\n\n"
         "            and gcal_key in gcal_pending_keys\n"
         "            and (not calendar_only or calendar_write_allowed)",
         "            calendar_write_allowed\n\n            and gcal_key\n\n"
         "            and gcal_key in gcal_pending_keys")
    once("        ):\n\n            raw = row.get(\"원문\", {})\n\n"
         "            if not isinstance(raw, dict):\n\n                raw = {}\n",
         "        ):\n\n            _record_gcal_pending_evidence(gcal_pending_file, gcal_key, row, logger=log)\n"
         "            raw = row.get(\"원문\", {})\n\n"
         "            if not isinstance(raw, dict):\n\n                raw = {}\n")
    # Fresh, explicit cancel notices do not need bid-start information.
    once("            if not begin_probe:\n\n                log(\"[GCAL][DEFER_NO_BEGIN] %s\" % gcal_key)",
         "            if not begin_probe and not is_cancel_notice(row):\n\n"
         "                log(\"[GCAL][DEFER_NO_BEGIN] %s\" % gcal_key)")
    once("                if (not args.no_send) and (not gcal_done):\n"
         "                    gcal_key = notice_event_key(row)\n                    try:",
         "                if calendar_write_allowed and (not gcal_done):\n"
         "                    gcal_key = notice_event_key(row)\n"
         "                    gcal_msg = None\n                    try:")
    once("                        gcal_pending_keys.add(gcal_key)\n\n"
         "                        save_gcal_pending()\n\n"
         "                        gcal_done = True",
         "                        gcal_pending_keys.add(gcal_key)\n\n"
         "                        save_gcal_pending()\n"
         "                        _record_gcal_pending_evidence(gcal_pending_file, gcal_key, row, gcal_msg, logger=log)\n\n"
         "                        gcal_done = True")
    ast.parse(source)
    return source


def self_test():
    import json
    import stat
    namespace = {}
    exec(HELPER, namespace)
    record = namespace["_record_gcal_pending_evidence"]
    with tempfile.TemporaryDirectory() as tmp:
        pending = Path(tmp) / "pending.txt"
        pending.write_text("TEST-000\n", encoding="utf-8")
        row = {"공고번호": "TEST", "차수": "000", "원문": {
               "bidBeginDt": "", "serviceKey": "SECRET-FAKE"},
               "수신번호": "PRIVATE-FAKE", "시작일시": ""}
        assert record(pending, "TEST-000", row)
        directory = Path(tmp) / "gcal_pending_evidence"
        files = list(directory.glob("*.json"))
        assert len(files) == 1
        first = files[0].read_text(encoding="utf-8")
        assert "SECRET-FAKE" not in first and "PRIVATE-FAKE" not in first
        assert json.loads(first)["row"]["시작일시"] == ""
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
        assert record(pending, "TEST-000", row)
        assert len(list(directory.glob("*.json"))) == 1
        assert files[0].read_text(encoding="utf-8") == first
        row["시작일시"] = "2099-02-01 12:00"
        assert record(pending, "TEST-000", row, "example")
        assert len(list(directory.glob("*.json"))) == 2
        assert record(pending, "CANCEL:TEST-001", row)
        assert not record(pending, "../outside", row)
        directory.chmod(0o755)
        assert not record(pending, "TEST-002", row)
        assert pending.read_text(encoding="utf-8") == "TEST-000\n"


def test_retry_flow(source):
    """Run the actual patched retry block against fake Calendar modules."""
    import sys
    import types
    from unittest.mock import patch
    tree = ast.parse(source)
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.If)
             and "calendar_write_allowed" in ast.dump(n.test)
             and "gcal_pending_keys" in ast.dump(n.test)]
    assert len(nodes) == 1
    block = ast.Module(body=[nodes[0]])
    block.type_ignores = []
    code = compile(block, "<retry-test>", "exec")
    parent = types.ModuleType("modules")
    parent.__path__ = []
    calendar = types.ModuleType("modules.calendar_sync")
    cancel = types.ModuleType("g2b_cancel_sync")
    def case(key, allowed, is_cancel, begin, expected_calls, expected_pending):
        calls, evidence, saves = [], [], []
        def sync(msg, logger=None):
            calls.append(msg)
            return ("cancel_not_tracked", "", "") if is_cancel else ("created", "", "id")
        calendar.sync_message_to_gcal = sync
        calendar.gcal_sync_filter_decision = lambda msg: (True, "mock")
        cancel.is_cancel_message = lambda msg: is_cancel
        data = {
            "calendar_write_allowed": allowed,
            "gcal_key": key,
            "gcal_pending_keys": {key},
            "gcal_pending_file": "unused",
            "row": {"원문": {}, "시작일시": begin},
            "log": lambda msg: None,
            "is_cancel_notice": lambda row: is_cancel,
            "build_gcal_message": lambda row: "mock",
            "_record_gcal_pending_evidence": lambda *a, **kw: evidence.append(1),
            "save_gcal_pending": lambda: saves.append(1),
            "gcal_done": False,
        }
        with patch.dict(sys.modules, {"modules": parent,
                 "modules.calendar_sync": calendar, "g2b_cancel_sync": cancel}):
            exec(code, data)
        assert len(calls) == expected_calls
        assert (key in data["gcal_pending_keys"]) == expected_pending
        assert len(evidence) == int(allowed)
        assert bool(saves) == (not expected_pending)
    case("TEST-000", True, False, "", 0, True)
    case("CANCEL:TEST-001", True, True, "", 1, False)
    case("TEST-000", False, False, "2099-01-01 10:00", 0, True)
    case("TEST-000", True, False, "2099-01-01 10:00", 1, False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("collector", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    self_test()
    path = args.collector / "main_send.py"
    original = path.read_text(encoding="utf-8")
    patched = patch_text(original)
    assert patch_text(patched) == patched
    compile(patched, str(path), "exec")
    test_retry_flow(patched)
    print("SELF_TEST_OK, syntax and idempotence OK")
    if args.apply and patched != original:
        suffix = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup = path.with_name(path.name + ".bak_" + suffix + "_gcal_pending_evidence")
        shutil.copy2(str(path), str(backup))
        fd, tmp = tempfile.mkstemp(prefix=".pending-patch-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(patched)
                out.flush()
                os.fsync(out.fileno())
            shutil.copymode(str(path), tmp)
            os.replace(tmp, str(path))
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        print("APPLY_OK")
    else:
        print("NO_WRITE")

if __name__ == "__main__":
    main()
