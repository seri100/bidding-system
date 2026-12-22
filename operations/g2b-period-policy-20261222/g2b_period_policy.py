"""G2B request-period policy and complete pagination (Python 3.7)."""
import json
from datetime import datetime, timedelta


def calendar_windows(begin, end, max_days=1):
    """Inclusive minute windows, aligned to calendar days, with no lost minutes."""
    if not isinstance(max_days, int) or isinstance(max_days, bool) or max_days < 1:
        raise ValueError("max_days must be a positive integer")
    start = datetime.strptime(str(begin), "%Y%m%d%H%M")
    finish = datetime.strptime(str(end), "%Y%m%d%H%M")
    if start > finish:
        raise ValueError("begin is after end")
    while start <= finish:
        stop = min(finish, (start + timedelta(days=max_days - 1)).replace(hour=23, minute=59))
        yield start.strftime("%Y%m%d%H%M"), stop.strftime("%Y%m%d%H%M")
        start = stop + timedelta(minutes=1)


def date_fields(url):
    """Service-specific limits; unknown services must not inherit a guessed policy."""
    if "PubDataOpnStdService" in url:
        op = url.rsplit("/", 1)[-1].lower()
        if "cntrct" in op:
            return "cntrctCnclsBgnDate", "cntrctCnclsEndDate", 1, True
        if "openg" in op or "scsbid" in op:
            return "opengBgnDt", "opengEndDt", 1, False
        if "bid" in op:
            return "bidNtceBgnDt", "bidNtceEndDt", 1, False
        raise ValueError("Unknown public-standard operation")
    if any(service in url for service in (
            "BidPublicInfoService", "ScsbidInfoService",
            "CntrctInfoService", "PrvtBidNtceService")):
        return "inqryBgnDt", "inqryEndDt", 7, False
    raise ValueError("Unknown G2B service")


def checked_items(payload):
    response = payload.get("response", {})
    if not response:
        for name, value in payload.items():
            if name.endswith("ResponseError") and isinstance(value, dict):
                response = value
                break
    code = str(response.get("header", {}).get("resultCode", ""))
    if code not in ("00", "0", "000"):
        raise RuntimeError("G2B API unsuccessful resultCode=" + code[:16])
    body = response.get("body", {})
    container = body.get("items") or []
    if isinstance(container, dict):
        items = container.get("item", container)
        if not items:
            items = []
        elif isinstance(items, dict):
            items = [items]
    else:
        items = container
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise ValueError("G2B items are malformed")
    raw_total = body.get("totalCount")
    total = int(raw_total) if raw_total not in (None, "") else None
    return items, total


def collect_pages(request, url, params, begin, end, max_pages=200):
    """Fetch every page of every legal window, or raise before returning results."""
    if max_pages < 1:
        raise ValueError("max_pages must be positive")
    first, last, days, dates_only = date_fields(url)
    rows_per_page = int(params.get("numOfRows", 999))
    if rows_per_page < 1:
        raise ValueError("numOfRows must be positive")
    result, seen = [], set()
    for bgn, stop in calendar_windows(begin, end, days):
        received = 0
        previous_pages = set()
        for page in range(1, max_pages + 1):
            query = dict(params, pageNo=page)
            query[first] = bgn[:8] if dates_only else bgn
            query[last] = stop[:8] if dates_only else stop
            try:
                response = request(query)
            except Exception as exc:
                raise RuntimeError("G2B request failed: " + type(exc).__name__) from None
            items, total = checked_items(response)
            fingerprint = json.dumps(items, ensure_ascii=False, sort_keys=True)
            if items and fingerprint in previous_pages:
                raise RuntimeError("G2B repeated page")
            previous_pages.add(fingerprint)
            received += len(items)
            for item in items:
                token = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if token not in seen:
                    seen.add(token)
                    result.append(item)
            if total is not None and received >= total:
                break
            if not items:
                if total is not None and received < total:
                    raise RuntimeError("G2B empty page before totalCount")
                break
            if total is None and len(items) < rows_per_page:
                break
        else:
            raise RuntimeError("G2B page limit reached before completion")
    return result
