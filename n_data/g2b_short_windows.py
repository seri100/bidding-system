"""Bounded, complete date-range detail queries for G2B (Python 3.7)."""
import json
from datetime import datetime, timedelta
from requests.exceptions import Timeout

FORMAT = "%Y%m%d%H%M"


def query_windows(params, minutes=15):
    """Overlap boundary minutes; callers deduplicate identical returned rows."""
    if minutes < 1:
        raise ValueError("window minutes must be positive")
    if params.get("bidNtceNo") or not all(
            params.get(k) for k in ("inqryBgnDt", "inqryEndDt")):
        return [dict(params)]
    begin = datetime.strptime(str(params["inqryBgnDt"]), FORMAT)
    end = datetime.strptime(str(params["inqryEndDt"]), FORMAT)
    if begin > end:
        raise ValueError("G2B query begins after end")
    windows = []
    while True:
        stop = min(begin + timedelta(minutes=minutes), end)
        windows.append(dict(params, inqryBgnDt=begin.strftime(FORMAT),
                            inqryEndDt=stop.strftime(FORMAT)))
        if stop == end:
            return windows
        begin = stop


def fetch_short_details(request, url, params, log, minutes=15, max_pages=200, split_on_timeout=True):
    """Return all pages/windows or raise. Never substitute empty rows on failure."""
    def fetch_one(query):
        rows = []
        try:
            for page in range(1, max_pages + 1):
                current = dict(query, pageNo=page)
                items = request(url, current)
                rows.extend(items)
                if len(items) < int(query.get("numOfRows", 999)):
                    return rows
            raise RuntimeError("API02 supplemental page limit: " + url.rsplit("/", 1)[-1])
        except Timeout:
            if not split_on_timeout:
                raise
            if query.get("bidNtceNo") or not all(
                    query.get(k) for k in ("inqryBgnDt", "inqryEndDt")):
                raise
            begin = datetime.strptime(query["inqryBgnDt"], FORMAT)
            end = datetime.strptime(query["inqryEndDt"], FORMAT)
            span = int((end - begin).total_seconds() // 60)
            if span <= 1:
                raise
            middle = begin + timedelta(minutes=span // 2)
            log("[API02][WINDOW_SPLIT] op=%s from=%s to=%s middle=%s" %
                (url.rsplit("/", 1)[-1], query["inqryBgnDt"],
                 query["inqryEndDt"], middle.strftime(FORMAT)))
            # Discard partially collected parent pages before retrying children.
            left = fetch_one(dict(query, inqryEndDt=middle.strftime(FORMAT)))
            right = fetch_one(dict(query, inqryBgnDt=middle.strftime(FORMAT)))
            return left + right

    windows = query_windows(params, minutes)
    result, seen = [], set()
    for query in windows:
        for item in fetch_one(query):
            token = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if token not in seen:
                seen.add(token)
                result.append(item)
    if len(windows) > 1:
        log("[API02][SHORT_WINDOWS] op=%s windows=%d rows=%d from=%s to=%s" %
            (url.rsplit("/", 1)[-1], len(windows), len(result),
             params["inqryBgnDt"], params["inqryEndDt"]))
    return result
