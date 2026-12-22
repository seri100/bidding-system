"""Disable automatic incentive-area lookup in the G2B API02 adapter.

Run with the collector's existing execution lock held:
  python3 disable_incentive_lookup.py /path/to/collector
  python3 disable_incentive_lookup.py /path/to/collector --apply

Default is test-only. --apply creates a private backup and atomically replaces
only the adapter after synthetic integration checks. No network calls are made.
Existing incentive fields and records are not removed. The four merge group
positions remain compatible, with an intentionally empty incentive group.
"""
import argparse
import datetime
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
from collections import Counter

MARKER = "MANUAL_INCENTIVE_REGION_V1"

def patch_source(source):
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise ValueError("unexpected marker count")
        return source
    start = " notice_cache = {}\n prefer_notice = [False]\n def incentive_for_notices(rows, query):\n"
    end = " def supplemental(params, rows):\n"
    if source.count(start) != 1 or source.count(end) != 1:
        raise ValueError("unexpected incentive helper layout")
    a = source.index(start)
    b = source.index(end, a)
    source = source[:a] + source[b:]
    start = "   if op == OPS[1]:\n"
    end = "   for item in items: grouped[identity(item)].append(item)\n"
    if source.count(start) != 1 or source.count(end) != 1:
        raise ValueError("unexpected supplemental layout")
    a = source.index(start)
    b = source.index(end, a)
    source = source[:a] + (
        "   if op == OPS[1]:  # MANUAL_INCENTIVE_REGION_V1\n"
        "    # Keep group index 1 empty; never request the unused incentive region.\n"
        "    log(\"[API02][MANUAL_INCENTIVE] incentive region lookup skipped\")\n"
        "    groups.append(grouped)\n"
        "    continue\n"
        "   items = []\n"
        "   for page in range(1, 201):\n"
        "    p[\"pageNo\"] = page\n"
        "    page_items = request(BASE + op, p)\n"
        "    items.extend(page_items)\n"
        "    if len(page_items) < 999: break\n"
        "   else: raise RuntimeError(\"API02 supplemental page limit: \" + op)\n"
    ) + source[b:]
    old = "  range_snapshots.put(query, groups, notice_fallback=prefer_notice[0])"
    if source.count(old) != 1:
        raise ValueError("unexpected snapshot layout")
    return source.replace(old, "  range_snapshots.put(query, groups)")

def load_adapter(path):
    spec = importlib.util.spec_from_file_location("_tested_g2b_api02", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def check(condition, label):
    if not condition:
        raise AssertionError(label)

def synthetic_test(adapter):
    no = "SYNTHETIC"
    ident = dict(bidNtceNo=no, bidNtceOrd="000")
    second = dict(bidNtceNo="SYNTHETIC2", bidNtceOrd="000")
    q = dict(inqryDiv=1, inqryBgnDt="202601010000", inqryEndDt="202601010100",
             serviceKey="synthetic", type="json", numOfRows=999, pageNo=1)
    base = "getBidPblancListInfoCnstwkPPSSrch02"
    calls, logs = [], []
    def mock_request(url, params, **kwargs):
        op = url.rsplit("/", 1)[-1]
        calls.append((op, params.get("pageNo")))
        if op == adapter.OPS[1]:
            raise AssertionError("incentive request must never occur")
        if op == base:
            return [dict(second if params.get("indstrytyCd") == "0040" else ident,
                         incntvRgnNm1="existing", prtcptPsblRgnNm="participant")]
        if op == adapter.OPS[0]:
            return [dict(i, sno=1, jntcontrctDutyRgnNm="joint", rgnDutyJntcontrctRt="49") for i in (ident, second)]
        if op == adapter.OPS[2]:
            return [dict(i, sno=1, subsiCnsttyCd="0037", subsiCnsttyNm="trade") for i in (ident, second)]
        if op == adapter.OPS[3]:
            check(params.get("bsnsDivCd") == "3", "attachment business division")
            return [dict(i, atchFileUrl="https://example.invalid/synthetic", atchFileNm="spec.pdf") for i in (ident, second)]
        raise AssertionError("unexpected operation")
    wrapped = adapter.install(mock_request, logs.append)
    row = wrapped(adapter.BASE + base, q)[0]
    check(Counter(op for op, _ in calls) == Counter([base, adapter.OPS[0], adapter.OPS[2], adapter.OPS[3]]),
          "only three supplemental operations")
    check(row["jntcontrctDutyRgnNm1"] == "joint" and row["rgnDutyJntcontrctRt"] == "49", "joint region")
    check(row["subsiCnsttyCd1"] == "0037", "subtrade")
    check(row["ntceSpecFileNm1"] == "spec.pdf", "attachment")
    check(row["prtcptPsblRgnNm"] == "participant", "participant preserved")
    check(row["incntvRgnNm1"] == "existing" and row["_api02_" + adapter.OPS[1]] == [], "existing field preserved")
    check(any("[API02][MANUAL_INCENTIVE]" in line for line in logs), "skip logged")
    # Different base request, same range; cached supplemental groups must retain their positions.
    row2 = wrapped(adapter.BASE + base, dict(q, indstrytyCd="0040"))[0]
    check(len(calls) == 5 and row2["subsiCnsttyCd1"] == "0037", "range snapshot reuse")
    check(any("[API02][RANGE_CACHE_HIT]" in line for line in logs), "range reuse logged")
    # Notice-specific mode must skip incentive too.
    row3 = wrapped(adapter.BASE + base, dict(q, inqryDiv=2, bidNtceNo=no, bidNtceOrd="000"))[0]
    check(len(calls) == 9 and row3["jntcontrctDutyRgnNm1"] == "joint", "notice-specific skip")
    # A mandatory supplemental failure must still propagate, never be treated as empty.
    def fail_request(url, params, **kwargs):
        if url.endswith(adapter.OPS[2]):
            raise RuntimeError("synthetic required detail failure")
        return mock_request(url, params, **kwargs)
    try:
        adapter.install(fail_request, lambda _: None)(adapter.BASE + base, q)
    except RuntimeError:
        pass
    else:
        raise AssertionError("required detail failure swallowed")
    # Verify pagination for a retained supplemental endpoint.
    pages = []
    def paged_request(url, params, **kwargs):
        if url.endswith(adapter.OPS[2]):
            pages.append(params["pageNo"])
            return [dict(ident, sno=1, subsiCnsttyCd="0037")] * 999 if params["pageNo"] == 1 else []
        return mock_request(url, params, **kwargs)
    adapter.install(paged_request, lambda _: None)(adapter.BASE + base, q)
    check(pages == [1, 2], "required detail pagination")
    check(all(op != adapter.OPS[1] for op, _ in calls), "zero incentive transmissions")
    print("MOCK_INTEGRATION_OK: required detail merge, pagination, range reuse, notice query, failure propagation, existing fields, zero incentive calls")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collector", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    root = args.collector.resolve()
    target = root / "g2b_api02.py"
    original = target.read_bytes()
    updated = patch_source(original.decode("utf-8")).encode("utf-8")
    compile(updated, target.name, "exec")
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory(prefix="test-incentive-") as d:
        staged = Path(d) / target.name
        staged.write_bytes(updated)
        synthetic_test(load_adapter(staged))
    if not args.apply:
        print("TEST_ONLY_OK")
        return
    if updated == original:
        print("ALREADY_APPLIED")
        return
    if target.read_bytes() != original:
        raise RuntimeError("source changed during testing")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup = target.with_name(target.name + ".bak_incentive_" + stamp)
    shutil.copy2(str(target), str(backup))
    backup.chmod(0o600)
    fd, temp = tempfile.mkstemp(prefix=".g2b_api02_", dir=str(root))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp, target.stat().st_mode & 0o777)
        os.replace(temp, str(target))
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print("APPLY_OK: adapter only; private backup retained")

if __name__ == "__main__":
    main()
