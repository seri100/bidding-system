"""Regression tests for complete G2B incentive-region range queries."""
import unittest
from datetime import datetime, timedelta
from requests.exceptions import ReadTimeout, HTTPError
from g2b_short_windows import query_windows, fetch_short_details
from g2b_api02 import install, BASE, OPS

URL = BASE + OPS[1]
def params(begin="202612220815", end="202612221015", size=999):
    return dict(inqryDiv=1, inqryBgnDt=begin, inqryEndDt=end,
                numOfRows=size, type="json", serviceKey="TEST_ONLY")

class ShortWindowTests(unittest.TestCase):
    def test_boundaries_cover_every_minute_and_final_end(self):
        p = params()
        windows = query_windows(p)
        self.assertEqual(len(windows), 8)
        covered = set()
        for w in windows:
            a = datetime.strptime(w["inqryBgnDt"], "%Y%m%d%H%M")
            b = datetime.strptime(w["inqryEndDt"], "%Y%m%d%H%M")
            self.assertLessEqual(b-a, timedelta(minutes=15))
            while a <= b:
                covered.add(a)
                a += timedelta(minutes=1)
        self.assertEqual(len(covered), 121)
        self.assertEqual(windows[-1]["inqryEndDt"], p["inqryEndDt"])
        self.assertNotIn("pageNo", p)

    def test_exact_duplicate_removed_but_distinct_region_preserved(self):
        rows = [dict(bidNtceNo="TEST", sno=1, IncntvRgnNm="A"),
                dict(bidNtceNo="TEST", sno=2, IncntvRgnNm="B")]
        result = fetch_short_details(lambda u,p: rows, URL, params(), lambda s:None)
        self.assertEqual(result, rows)

    def test_every_page_collected(self):
        calls=[]
        def request(u,p):
            calls.append(p["pageNo"])
            return [{"sno":1},{"sno":2}] if p["pageNo"]==1 else [{"sno":3}]
        self.assertEqual(len(fetch_short_details(request,URL,
                         params(end="202612220820",size=2),lambda s:None)),3)
        self.assertEqual(calls,[1,2])

    def test_timeout_subdivision_recovers_complete_interval(self):
        calls=[]
        def request(u,p):
            a=datetime.strptime(p["inqryBgnDt"],"%Y%m%d%H%M")
            b=datetime.strptime(p["inqryEndDt"],"%Y%m%d%H%M")
            calls.append((a,b))
            if b-a>timedelta(minutes=4): raise ReadTimeout()
            return [{"minute":(a+timedelta(minutes=i)).strftime("%H%M")}
                    for i in range(int((b-a).total_seconds()//60)+1)]
        result=fetch_short_details(request,URL,params(end="202612220830"),lambda s:None)
        self.assertEqual(len(result),16)
        self.assertTrue(any(b-a>timedelta(minutes=4) for a,b in calls))

    def test_unresolved_minimum_window_raises(self):
        def request(u,p): raise ReadTimeout()
        with self.assertRaises(ReadTimeout):
            fetch_short_details(request,URL,params(end="202612220816"),lambda s:None)

    def test_http_failure_does_not_become_empty_success(self):
        def request(u,p): raise HTTPError()
        with self.assertRaises(HTTPError):
            fetch_short_details(request,URL,params(),lambda s:None)

    def test_page_limit_does_not_become_partial_success(self):
        with self.assertRaises(RuntimeError):
            fetch_short_details(lambda u,p:[{"sno":p["pageNo"]}],URL,
                params(end="202612220815",size=1),lambda s:None,max_pages=2)

    def test_single_notice_and_zero_length_window(self):
        p=params(); p["bidNtceNo"]="TEST"
        self.assertEqual(query_windows(p),[p])
        self.assertEqual(len(query_windows(params(end="202612220815"))),1)

    def test_adapter_does_not_cache_incomplete_details(self):
        failed=[True]; detail_calls=[]
        def request(url,p,timeout=25):
            if "PPSSrch" in url: return [{"bidNtceNo":"TEST","bidNtceOrd":"000"}]
            if url.endswith(OPS[1]):
                detail_calls.append(dict(p))
                if failed[0]: raise ReadTimeout()
                return [{"bidNtceNo":"TEST","bidNtceOrd":"000","sno":1,"IncntvRgnNm":"A"}]
            return []
        wrapped=install(request,lambda s:None)
        p=params(end="202612220816")
        with self.assertRaises(ReadTimeout):
            wrapped(BASE+"getBidPblancListInfoCnstwkPPSSrch02",p)
        failed[0]=False
        result=wrapped(BASE+"getBidPblancListInfoCnstwkPPSSrch02",p)
        self.assertEqual(result[0]["incntvRgnNm1"],"A")
        self.assertEqual(len(detail_calls),3)


    def test_notice_fallback_queries_every_page_identity_and_caches_per_notice(self):
        counts={"range":0,"notice":[]}
        def request(url,p,timeout=25):
            if "PPSSrch" in url:
                return [{"bidNtceNo":p.get("testNo","A"),"bidNtceOrd":"000"}]
            if url.endswith(OPS[1]):
                if not p.get("bidNtceNo"):
                    counts["range"]+=1
                    raise ReadTimeout()
                counts["notice"].append(p["bidNtceNo"])
                return [{"bidNtceNo":p["bidNtceNo"],"bidNtceOrd":"000",
                         "sno":1,"IncntvRgnNm":p["bidNtceNo"]}]
            return []
        wrapped=install(request,lambda s:None)
        p=params()
        first=wrapped(BASE+"getBidPblancListInfoCnstwkPPSSrch02",dict(p,testNo="A"))
        second=wrapped(BASE+"getBidPblancListInfoCnstwkPPSSrch02",dict(p,testNo="B"))
        self.assertEqual(first[0]["incntvRgnNm1"],"A")
        self.assertEqual(second[0]["incntvRgnNm1"],"B")
        self.assertEqual(counts,{"range":1,"notice":["A","B"]})

    def test_notice_fallback_rejects_unrelated_identity(self):
        def request(url,p,timeout=25):
            if "PPSSrch" in url: return [{"bidNtceNo":"A","bidNtceOrd":"000"}]
            if url.endswith(OPS[1]):
                if not p.get("bidNtceNo"): raise ReadTimeout()
                return [{"bidNtceNo":"OTHER","bidNtceOrd":"000"}]
            return []
        with self.assertRaises(ValueError):
            install(request,lambda s:None)(
                BASE+"getBidPblancListInfoCnstwkPPSSrch02",params())


    def test_alert_suppression_requires_complete_successful_fallback(self):
        try:
            import error_alert_monitor as monitor
        except ImportError:
            self.skipTest("Run with the deployed monitor on PYTHONPATH for alert integration")
        failed="[API][REQUEST_FAILED] page=1 url="+URL+" error=ReadTimeout status=-"
        recovered=failed+"\n[API02][NOTICE_FALLBACK_COMPLETE] notices=2 rows=1\n[COLLECTION][COMPLETE]\n[MAIN] END\n"
        self.assertNotIn("수집",monitor.analyze_log(recovered,0,True))
        retry=recovered.replace("[API][REQUEST_FAILED]", "[API][RETRY]")
        self.assertNotIn("수집",monitor.analyze_log(retry,0,True))
        self.assertIn("수집",monitor.analyze_log(retry,1,True))
        self.assertIn("수집",monitor.analyze_log(retry.replace(URL,BASE+OPS[0]),0,True))
        self.assertIn("수집",monitor.analyze_log(recovered,1,True))
        self.assertIn("수집",monitor.analyze_log(failed+"\n[MAIN] END",0,True))
        other=recovered.replace(URL,BASE+OPS[0])
        self.assertIn("수집",monitor.analyze_log(other,0,True))


    def test_alert_patch_upgrades_previous_filter_idempotently(self):
        from patch_g2b_window_alerts import patched, REPLACEMENT, ANCHOR
        baseline="def analyze_log(text, return_code, nas_ok):\n    lines=text.splitlines()\n"+ANCHOR+"\n            pass\n"
        current=patched(baseline)
        self.assertEqual(patched(current),current)
        previous=current.replace(
            'if (recovered_incentive_range and any(marker in line for marker in ("[API][REQUEST_FAILED]", "[API][RETRY]"))',
            'if (recovered_incentive_range and "[API][REQUEST_FAILED]" in line')
        self.assertEqual(patched(previous),current)

if __name__=="__main__": unittest.main(verbosity=2)
