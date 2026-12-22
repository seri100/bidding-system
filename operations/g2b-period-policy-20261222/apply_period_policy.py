"""Reviewable G2B period fixes. No credentials or runtime records are embedded."""
import argparse
import ast
import hashlib
import os
import json
import re
import fcntl
import shutil
from datetime import datetime
from pathlib import Path

OLD_MARK = "# G2B_PERIOD_POLICY_20261222"
MARK = "# G2B_PERIOD_POLICY_20261222_V2"

def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("Source context differs from reviewed baseline")
    return source.replace(before, after, 1)

def replace_function(source, name, replacement):
    tree = ast.parse(source)
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            begin = min([node.lineno] + [d.lineno for d in node.decorator_list]) - 1
            finish = tree.body[i+1].lineno - 1 if i+1 < len(tree.body) else len(source.splitlines())
            lines = source.splitlines(True)
            return "".join(lines[:begin]) + replacement.rstrip() + "\n\n" + "".join(lines[finish:])
    raise ValueError("Function not found: " + name)


def public_transport_policy(source):
    source = replace_once(source,
        '    params={"serviceKey": key, "pageNo": page, "numOfRows": rows, "_type": "json"}',
        '    from urllib.parse import unquote\n'
        '    key = unquote(key)\n'
        '    params={"serviceKey": key, "pageNo": page, "numOfRows": rows, "_type": "json"}')
    # Keep credentials out of HTTP exception text and daily logs.
    source = replace_once(source,
        "\n    r.raise_for_status()\n",
        "\n    try:\n"
        "        r.raise_for_status()\n"
        "    except Exception:\n"
        "        raise RuntimeError('G2B HTTP failure status=' + str(getattr(r, 'status_code', '-'))) from None\n")
    return source

def transform(relative, source):
    if MARK in source:
        return source
    if OLD_MARK in source:
        if relative == "g2b/publicdata_notice.py":
            source = public_transport_policy(source)
        source = source.replace(OLD_MARK, MARK)
        if relative.endswith(".py"):
            compile(source, relative, "exec")
        return source
    if relative == "g2b/run_publicdata.sh":
        # Blank lines after a continuation ended the command before its arguments.
        source = re.sub(r"\\\n(?:[ \t]*\n)+", lambda match: "\\\n", source)
        source = source.lstrip("\n")
        source = source.rstrip() + '\n\nexit "$RC"\n'
    elif relative == "bidsync/collect_award_db_fixed.py":
        source = replace_once(source,
            "    step = timedelta(days=chunk_days)",
            "    if not isinstance(chunk_days, int) or isinstance(chunk_days, bool) or chunk_days < 1:\n"
            "        raise ValueError('chunk_days must be positive')\n"
            "    step = timedelta(days=min(chunk_days, 7))")
        old = ("    range_days = (end_date - start_date).days + 1\n"
               "    if actual_inqry_div != InqryDiv.BID_NO and range_days > max_call_days:\n"
               "        start_date = end_date - timedelta(days=max_call_days - 1)")
        source = replace_once(source, old,
            "    if max_call_days < 1:\n"
            "        raise ValueError('max_call_days must be positive')\n"
            "    chunk_days = min(chunk_days, max_call_days, 7)")
    elif relative == "server-21/get_openg_result_daily.py":
        begin = source.index("    for ind in IND:")
        finish = source.index("    if not rows:", begin)
        block = source[begin:finish]
        block = replace_once(block, "d=fetch(ind,s,e,p)", "d=fetch(ind,window_bgn,window_end,p)")
        source = source[:begin] + (
            "    from g2b_period_policy import calendar_windows\n"
            "    for window_bgn, window_end in calendar_windows(s, e, 7):\n"
            + "".join("    "+line if line.strip() else line for line in block.splitlines(True))
        ) + source[finish:]
        source = replace_once(source,
            "    r=requests.get(BASE_URL,params=p,timeout=30).json()",
            "    from g2b_period_policy import checked_items\n"
            "    response=requests.get(BASE_URL,params=p,timeout=30)\n"
            "    response.raise_for_status()\n"
            "    r=response.json()\n"
            "    checked_items(r)")
    elif relative == "server-21/get_notice_daily.py":
        source = replace_function(source, "fetch_paged_scsbid", '''
def fetch_paged_scsbid(url: str, key: str, bgn: str, end_: str, label: str) -> List[Dict[str, Any]]:
    from g2b_period_policy import collect_pages
    def request(params):
        print("[FETCH] %s from=%s to=%s page=%s" %
              (label, params["inqryBgnDt"], params["inqryEndDt"], params["pageNo"]))
        response = requests.get(url, params=params, timeout=20)
        response.raise_for_status()
        return response.json()
    rows = collect_pages(request, url,
        dict(serviceKey=key, inqryDiv=1, type="json", numOfRows=999), bgn, end_)
    result, seen = [], set()
    for item in rows:
        keyt = (item.get("bidNtceNo"), item.get("bidNtceOrd") or "000")
        if keyt not in seen:
            seen.add(keyt)
            item["key"] = keyt
            result.append(item)
    return result
''')
    elif relative == "bid_collector/api_client.py":
        source = replace_once(source,
            "    def _fetch_all_pages(self, endpoint, base_params):",
            "    def _fetch_all_pages_one_window(self, endpoint, base_params):")
        pos = source.index("    def _fetch_all_pages_one_window")
        wrapper = '''    def _fetch_all_pages(self, endpoint, base_params):
        from g2b_period_policy import calendar_windows
        begin, end = base_params.get("inqryBgnDt"), base_params.get("inqryEndDt")
        if not begin or not end:
            return self._fetch_all_pages_one_window(endpoint, dict(base_params))
        from g2b_period_policy import collect_pages
        def request(params):
            data = self._request(endpoint, params)
            if data is None:
                raise RuntimeError("G2B request failed before period completion")
            return data
        return collect_pages(request, self.base_url + "/" + endpoint,
                             dict(base_params), begin, end, max_pages=MAX_PAGES)

'''
        source = source[:pos] + wrapper + source[pos:]
    elif relative == "seri_Alarm_Server3/gd_2512.py":
        source = replace_once(source,
            "                 nationwide_bids=None):",
            "                 nationwide_bids=None, _period_end=None, _period_begin=None):")
        source = replace_once(source,
            "    now = datetime.datetime.now()\n\n    endtime = now.strftime",
            "    now = _period_end or datetime.datetime.now()\n"
            "    if hours <= 0:\n"
            "        raise ValueError('hours must be positive')\n"
            "    if hours > 144:\n"
            "        from g2b_period_policy import calendar_windows\n"
            "        first = (now - datetime.timedelta(hours=hours)).strftime('%Y%m%d%H%M')\n"
            "        last = now.strftime('%Y%m%d%H%M')\n"
            "        merged = {r: [] for r in region_keywords}\n"
            "        count = 0\n"
            "        for begin, stop in calendar_windows(first, last, 6):\n"
            "            a = datetime.datetime.strptime(begin, '%Y%m%d%H%M')\n"
            "            b = datetime.datetime.strptime(stop, '%Y%m%d%H%M')\n"
            "            if a == b:\n"
            "                part_hours = 1.0/60\n"
            "            else:\n"
            "                part_hours = (b-a).total_seconds()/3600.0\n"
            "            part, total = collect_bids(api_key, codes, min_budget, region_keywords,\n"
            "                hours=part_hours, nationwide_bids=nationwide_bids, _period_end=b, _period_begin=a)\n"
            "            for region, rows in part.items():\n"
            "                merged.setdefault(region, []).extend(rows)\n"
            "            count += total\n"
            "        return merged, count\n\n"
            "    endtime = now.strftime")
        source = replace_once(source,
            '    begintime = (now - datetime.timedelta(hours=hours)).strftime("%Y%m%d%H%M")',
            '    begintime = (_period_begin or (now - datetime.timedelta(hours=hours))).strftime("%Y%m%d%H%M")')
    elif relative == "g2b/publicdata_notice.py":
        source = replace_once(source,
            "def fetch_publicdata(base, path, key, page=1, rows=DEFAULT_ROWS):",
            "def fetch_publicdata(base, path, key, page=1, rows=DEFAULT_ROWS, extra_params=None):")
        source = replace_once(source,
            '    url=f"{base.rstrip(\'/\')}{path}"',
            '    params.update(extra_params or {})\n    params["type"] = "json"\n\n'
            '    url=f"{base.rstrip(\'/\')}{path}"')
        source = replace_once(source,
            '    ap.add_argument("--pages", type=int, default=3)',
            '    ap.add_argument("--pages", type=int, default=200)\n'
            '    ap.add_argument("--from-dt", default=None, help="YYYYMMDDHHMM")\n'
            '    ap.add_argument("--to-dt", default=None, help="YYYYMMDDHHMM")\n'
            '    ap.add_argument("--lookback-days", type=int, default=7)')
        begin = source.index("    # 다중 엔드포인트 조회/병합")
        finish = source.index("    if not all_items:", begin)
        replacement = '''    # Explicit ranges, bounded per service; never mistake an API error for zero rows.
    from g2b_period_policy import collect_pages
    if args.lookback_days < 1:
        raise ValueError("lookback-days must be positive")
    if bool(args.from_dt) != bool(args.to_dt):
        raise ValueError("from-dt and to-dt must be supplied together")
    now = dt.datetime.now()
    begin = args.from_dt or (now-dt.timedelta(days=args.lookback_days)).strftime("%Y%m%d%H%M")
    end = args.to_dt or now.strftime("%Y%m%d%H%M")
    all_items = []
    for path in [p.strip() for p in paths if p.strip()]:
        url = base.rstrip("/") + path
        def request(query):
            return fetch_publicdata(base, path, key, page=query["pageNo"],
                                    rows=args.rows, extra_params=query)
        items = collect_pages(request, url,
                              dict(numOfRows=args.rows, type="json", inqryDiv=1),
                              begin, end, max_pages=args.pages)
        print("[INFO] %s from=%s to=%s rows=%s" % (path, begin, end, len(items)))
        all_items.extend(items)

'''
        source = source[:begin] + replacement + source[finish:]
    else:
        raise ValueError("Unreviewed path " + relative)
    if relative == "g2b/publicdata_notice.py":
        source = public_transport_policy(source)
    source = source.rstrip() + "\n\n" + MARK + "\n"
    if relative.endswith(".py"):
        compile(source, relative, "exec")
    return source

TARGETS = (
    "g2b/publicdata_notice.py",
    "g2b/run_publicdata.sh",
    "server-21/get_openg_result_daily.py",
    "server-21/get_notice_daily.py",
    "bidsync/collect_award_db_fixed.py",
    "bid_collector/api_client.py",
    "seri_Alarm_Server3/gd_2512.py",
)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("/home/pi"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--plan", type=Path)
    args = ap.parse_args()
    edits = {}
    hashes = {}
    for relative in TARGETS:
        path = args.root / relative
        hashes[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        source = path.read_text(encoding="utf-8-sig")
        edits[path] = transform(relative, source).encode("utf-8")
    helper = Path(__file__).with_name("g2b_period_policy.py").read_bytes()
    compile(helper, "g2b_period_policy.py", "exec")
    for directory in sorted(set(str(Path(x).parent) for x in TARGETS)):
        edits[args.root / directory / "g2b_period_policy.py"] = helper
    for path, content in edits.items():
        print("REVIEW", path.relative_to(args.root), hashlib.sha256(content).hexdigest())
    if not args.apply:
        if args.plan:
            args.plan.write_text(json.dumps(hashes, sort_keys=True, indent=2)+"\n")
        return
    if not args.plan or not args.plan.exists():
        raise SystemExit("Apply requires the reviewed --plan")
    if json.loads(args.plan.read_text()) != hashes:
        raise SystemExit("Live sources changed since review; abort")
    handles = []
    for lock in (args.root/"g2b/.publicdata.lock",
                 Path("/tmp/seri_gon_auto.lock"),
                 Path("/tmp/bidsync_cnstwk.lock"), Path("/tmp/bidsync_thng.lock")):
        handle = lock.open("a")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Collector is busy; retry when its run completes")
        handles.append(handle)
    if any(hashlib.sha256((args.root/relative).read_bytes()).hexdigest() != expected
           for relative, expected in hashes.items()):
        raise SystemExit("Source changed while acquiring collector locks; abort")
    edits = dict(sorted(edits.items(), key=lambda pair: pair[0].name != "g2b_period_policy.py"))
    backup = args.root / "g2b-period-backups" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup.mkdir(parents=True, mode=0o700)
    originals = {}
    for path in edits:
        originals[path] = path.read_bytes() if path.exists() else None
        if path.exists():
            target = backup / path.relative_to(args.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(path), str(target))
    try:
        for path, content in edits.items():
            tmp = path.with_name(path.name + ".period.tmp")
            tmp.write_bytes(content)
            tmp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
            os.replace(str(tmp), str(path))
    except Exception:
        for path, content in originals.items():
            if content is None:
                if path.exists(): path.unlink()
            else:
                path.write_bytes(content)
        raise
    print("BACKUP", backup)

if __name__ == "__main__":
    main()
