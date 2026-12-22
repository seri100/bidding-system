"""G2B 2026-11-03 API migration. Python 3.7 compatible."""
import re
from collections import defaultdict
BASE = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/"
OPS = (
 "getBidPblancJntcontrctDutyRgnListInfo02",
 "getBidPblancIncntvRgnListInfo02",
 "getBidPblancSubsiCnsttyIndstrytyListInfo02",
 "getBidPblancListInfoAtchFileInfo02",
)
def identity(row):
 return (str(row.get("bidNtceNo", "")).strip(),
         str(row.get("bidNtceOrd", "000")).strip().zfill(3))
def migrate_url(url):
 if re.match(r"https?://apis\.data\.go\.kr/1230000/(?:ad/)?BidPublicInfoService(?:02)?/", url):
  op = url.rsplit("/", 1)[-1]
  return BASE + (op if op.endswith("02") else op + "02")
 return url
def merge(row, groups):
 key = identity(row)
 for index, grouped in enumerate(groups):
  details = grouped.get(key, [])
  row["_api02_" + OPS[index]] = details
  for pos, item in enumerate(details, 1):
   try: seq = int(item.get("sno", pos))
   except (ValueError, TypeError): seq = pos
   if index == 0:
    name = item.get("JntcontrctDutyRgnNm") or item.get("jntcontrctDutyRgnNm")
    if name and 1 <= seq <= 3: row["jntcontrctDutyRgnNm%d" % seq] = name
    if item.get("rgnDutyJntcontrctRt") not in (None, ""):
     row["rgnDutyJntcontrctRt"] = item["rgnDutyJntcontrctRt"]
   elif index == 1:
    name = item.get("IncntvRgnNm") or item.get("incntvRgnNm")
    if name and 1 <= seq <= 4: row["incntvRgnNm%d" % seq] = name
   elif index == 2 and 1 <= seq <= 10:
    for field in ("subsiCnsttyCd", "subsiCnsttyNm", "subsiCnsttyIndstrytyEvlRt"):
     if item.get(field) not in (None, ""): row[field + str(seq)] = item[field]
   elif index == 3:
    url = item.get("atchFileUrl")
    if not url: continue
    slots = range(1, 11)
    if any(row.get("ntceSpecDocUrl%d" % n) == url for n in slots): continue
    slot = next((n for n in slots if not row.get("ntceSpecDocUrl%d" % n)), None)
    if slot is not None:
     row["ntceSpecDocUrl%d" % slot] = url
     row["ntceSpecFileNm%d" % slot] = item.get("atchFileNm", "")
 return row
def install(request, log):
 # API_FAILURE_CONTEXT_20261217
 from g2b_error_context import contextual_request as _n_data_contextual_request
 request = _n_data_contextual_request(request)
 cache = {}
 notice_cache = {}
 prefer_notice = [False]
 def incentive_for_notices(rows, query):
  from g2b_short_windows import fetch_short_details
  result = []
  keys = sorted(set(identity(row) for row in rows))
  for no, order in keys:
   if not no: raise ValueError("API02 notice fallback missing identity")
   key = (no, order)
   if key not in notice_cache:
    p = {k: query[k] for k in ("serviceKey", "type") if k in query}
    p.update(inqryDiv=2, bidNtceNo=no, bidNtceOrd=order, numOfRows=999)
    details = fetch_short_details(request, BASE + OPS[1], p, log)
    if any(identity(item) != key for item in details):
     raise ValueError("API02 notice fallback identity mismatch")
    notice_cache[key] = details
   result.extend(notice_cache[key])
  log("[API02][NOTICE_FALLBACK_COMPLETE] notices=%d rows=%d" % (len(keys), len(result)))
  return result
 def supplemental(params, rows):
  query = {k: params[k] for k in ("serviceKey", "inqryDiv", "inqryBgnDt", "inqryEndDt",
           "bidNtceNo", "bidNtceOrd", "type") if k in params}
  token = (tuple(sorted((k, str(v)) for k,v in query.items() if k != "serviceKey")),
           tuple(sorted(set(identity(row) for row in rows))))
  if token in cache: return cache[token]
  groups = []
  for op in OPS:
   grouped = defaultdict(list)
   p = dict(query, numOfRows=999)
   if op == OPS[3]: p["bsnsDivCd"] = "3"
   if op == OPS[1]:
    from requests.exceptions import Timeout
    from g2b_short_windows import fetch_short_details
    if prefer_notice[0]:
     items = incentive_for_notices(rows, query)
    else:
     try:
      items = fetch_short_details(
       lambda u, q: request(u, q, timeout=10), BASE + op, p, log,
       split_on_timeout=False)
     except Timeout:
      log("[API02][NOTICE_FALLBACK] time range unavailable; querying collected notice identities")
      items = incentive_for_notices(rows, query)
      prefer_notice[0] = True
   else:
    items = []
    for page in range(1, 201):
     p["pageNo"] = page
     page_items = request(BASE + op, p)
     items.extend(page_items)
     if len(page_items) < 999: break
    else: raise RuntimeError("API02 supplemental page limit: " + op)
   for item in items: grouped[identity(item)].append(item)
   log("[API02][DETAIL] %s rows=%d" % (op, sum(map(len, grouped.values()))))
   groups.append(grouped)
  cache[token] = groups
  return groups
 def wrapped(url, params, timeout=25):
  url = migrate_url(url)
  items = request(url, params, timeout=timeout)
  op = url.rsplit("/", 1)[-1]
  if items and op in ("getBidPblancListInfoCnstwk02", "getBidPblancListInfoCnstwkPPSSrch02"):
   groups = supplemental(params, items)
   for row in items: merge(row, groups)
  return items
 return wrapped
