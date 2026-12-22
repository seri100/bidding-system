"""No sends or database writes: period policy and real-source integration tests."""
import ast
import datetime as dt
import json
import os
import sys
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any, Dict, List
from g2b_period_policy import calendar_windows, checked_items, collect_pages, date_fields
from apply_period_policy import transform, TARGETS

BID = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/getBidPblancListInfoCnstwk02"
AWARD = "https://apis.data.go.kr/1230000/as/ScsbidInfoService/getOpengResultListInfoCnstwk"
STD = "https://apis.data.go.kr/1230000/ao/PubDataOpnStdService/"
ROOT = Path(os.environ.get("G2B_AUDIT_ROOT", "/home/pi"))

def payload(items, total=None, code="00"):
    body = {"items":items}
    if total is not None: body["totalCount"] = total
    return {"response":{"header":{"resultCode":code},"body":body}}

def source(relative):
    path = ROOT/relative
    if not path.exists(): raise unittest.SkipTest("Authorized collector source unavailable")
    return transform(relative, path.read_text(encoding="utf-8-sig"))

def functions(text, names, namespace):
    nodes = [n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name in names]
    module = ast.Module(body=nodes)
    ast.fix_missing_locations(module)
    exec(compile(module,"extracted-functions","exec"),namespace)
    return namespace

class PolicyTests(unittest.TestCase):
    def test_month_is_fully_covered_in_seven_day_windows(self):
        windows=list(calendar_windows("202612010721","202612311530",7))
        self.assertEqual(len(windows),5)
        self.assertEqual(windows[0][0],"202612010721")
        self.assertEqual(windows[-1][1],"202612311530")
        previous=None
        for begin,end in windows:
            a=dt.datetime.strptime(begin,"%Y%m%d%H%M"); b=dt.datetime.strptime(end,"%Y%m%d%H%M")
            self.assertLessEqual((b.date()-a.date()).days+1,7)
            if previous is not None: self.assertEqual(a,previous+dt.timedelta(minutes=1))
            previous=b

    def test_midnight_year_and_leap_day(self):
        self.assertEqual(list(calendar_windows("202612312359","202701010001",1)),
            [("202612312359","202612312359"),("202701010000","202701010001")])
        self.assertEqual(len(list(calendar_windows("202802280000","202803012359",1))),3)

    def test_invalid_ranges_fail(self):
        for begin,end,days in [("202612020000","202612010000",1),
                               ("bad","202612010000",1),
                               ("202612010000","202612020000",0)]:
            with self.assertRaises(ValueError): list(calendar_windows(begin,end,days))

    def test_api_specific_fields_and_limits(self):
        self.assertEqual(date_fields(BID)[2],7)
        self.assertEqual(date_fields(AWARD)[2],7)
        self.assertEqual(date_fields(STD+"getDataSetOpnStdBidPblancInfo"),("bidNtceBgnDt","bidNtceEndDt",1,False))
        self.assertEqual(date_fields(STD+"getDataSetOpnStdCntrctInfo"),("cntrctCnclsBgnDate","cntrctCnclsEndDate",1,True))
        with self.assertRaises(ValueError): date_fields("https://example.invalid")

    def test_items_variants(self):
        row={"bidNtceNo":"TEST"}
        for items in ([row],{"item":[row]},{"item":row},row):
            self.assertEqual(checked_items(payload(items))[0],[row])

    def test_api_failure_cannot_mean_zero(self):
        with self.assertRaises(RuntimeError): checked_items(payload([],code="03"))

    def test_alternate_provider_error_is_not_empty_success(self):
        with self.assertRaisesRegex(RuntimeError, "resultCode=08"):
            checked_items({"nkoneps.com.response.ResponseError":{"header":{"resultCode":"08"}}})

    def test_all_pages_of_every_window_and_unique_rows(self):
        calls=[]
        def request(p):
            calls.append(dict(p))
            return payload([{"id":p["inqryBgnDt"]+"-"+str(p["pageNo"])}],2)
        rows=collect_pages(request,BID,{"numOfRows":1},"202612010000","202612102359")
        self.assertEqual(len(rows),4)
        self.assertEqual([p["pageNo"] for p in calls],[1,2,1,2])
        self.assertEqual(calls[-1]["inqryEndDt"],"202612102359")

    def test_public_standard_period_is_one_calendar_day(self):
        calls=[]
        def request(p): calls.append(p); return payload([],0)
        collect_pages(request,STD+"getDataSetOpnStdBidPblancInfo",{"numOfRows":10},
                      "202612012359","202612030005")
        self.assertEqual(len(calls),3)
        for p in calls: self.assertEqual(p["bidNtceBgnDt"][:8],p["bidNtceEndDt"][:8])

    def test_contract_uses_date_fields(self):
        calls=[]
        collect_pages(lambda p:calls.append(p) or payload([],0),
            STD+"getDataSetOpnStdCntrctInfo",{"numOfRows":10},"202612010000","202612022359")
        self.assertEqual(calls[0]["cntrctCnclsBgnDate"],"20261201")
        self.assertEqual(calls[1]["cntrctCnclsEndDate"],"20261202")

    def test_empty_page_before_total_fails(self):
        with self.assertRaises(RuntimeError):
            collect_pages(lambda p:payload([],5),BID,{},"202612010000","202612010100")

    def test_repeated_page_and_page_limit_fail(self):
        for cap in (1,3):
            with self.assertRaises(RuntimeError):
                collect_pages(lambda p:payload([{"id":"SAME"}],5),
                    BID,{"numOfRows":1},"202612010000","202612010100",max_pages=cap)

    def test_mid_range_exception_does_not_return_partial(self):
        calls=[]
        def request(p):
            calls.append(p)
            if len(calls)>1: raise RuntimeError("TEST FAILURE")
            return payload([{"id":1}],1)
        with self.assertRaises(RuntimeError):
            collect_pages(request,BID,{},"202612010000","202612102359")

    def test_same_notice_distinct_detail_rows_preserved(self):
        rows=collect_pages(lambda p:payload([{"bidNtceNo":"TEST","sno":1},{"bidNtceNo":"TEST","sno":2}],2),
                          BID,{},"202612010000","202612102359")
        self.assertEqual(len(rows),2)

class SourceIntegrationTests(unittest.TestCase):
    def test_all_seven_sources_compile_and_patch_is_idempotent(self):
        for relative in TARGETS:
            new=source(relative)
            if relative.endswith('.py'):
                compile(new,relative,"exec")
            else:
                subprocess.run(['bash','-n'],input=new,text=True,check=True)
            self.assertEqual(transform(relative,new),new)

    def test_sixty_day_collector_keeps_whole_requested_range(self):
        calls=[]
        text=source("server-21/get_openg_result_daily.py")
        ns={"datetime":dt.datetime,"timedelta":dt.timedelta,"IND":["0037","0040"],
            "ROWS":999,"print":lambda *a,**k:None}
        ns["fetch"]=lambda ind,b,e,page:calls.append((ind,b,e,page)) or []
        functions(text,{"main","daterange"},ns)
        expected=ns["daterange"](); ns["main"]()
        per_ind=[x for x in calls if x[0]=="0037"]
        self.assertEqual(per_ind[0][1],expected[0])
        self.assertEqual(per_ind[-1][2],expected[1])
        self.assertGreaterEqual(len(per_ind),9)
        for _,begin,end,page in calls:
            self.assertEqual(page,1)
            a=dt.datetime.strptime(begin,"%Y%m%d%H%M"); b=dt.datetime.strptime(end,"%Y%m%d%H%M")
            self.assertLessEqual((b.date()-a.date()).days+1,7)

    def test_bidsync_caps_chunks_without_truncating_history(self):
        ns={"datetime":dt.datetime,"timedelta":dt.timedelta}
        functions(source("bidsync/collect_award_db_fixed.py"),{"iter_windows"},ns)
        start,end=dt.datetime(2026,10,1),dt.datetime(2026,12,21)
        windows=list(ns["iter_windows"](start,end,30))
        self.assertEqual(windows[0][0],start); self.assertEqual(windows[-1][1],end)
        self.assertTrue(all((b-a).days+1<=7 for a,b in windows))
        with self.assertRaises(ValueError): list(ns["iter_windows"](start,end,0))
        text=source("bidsync/collect_award_db_fixed.py")
        self.assertNotIn("start_date = end_date - timedelta(days=max_call_days - 1)",text)

    def test_server21_manual_range_pages_reset_for_each_window(self):
        calls=[]
        def get(url,params,timeout):
            calls.append(dict(params))
            return types.SimpleNamespace(raise_for_status=lambda:None,
                json=lambda:payload([{"bidNtceNo":params["inqryBgnDt"],"bidNtceOrd":"000"}],1))
        ns={"requests":types.SimpleNamespace(get=get),"List":List,"Dict":Dict,"Any":Any}
        functions(source("server-21/get_notice_daily.py"),{"fetch_paged_scsbid"},ns)
        rows=ns["fetch_paged_scsbid"](AWARD,"TEST_ONLY","202612010000","202612202359","TEST")
        self.assertEqual(len(rows),3)
        self.assertEqual([x["pageNo"] for x in calls],[1,1,1])

    def test_award_client_long_manual_range_and_failure_propagation(self):
        text=source("bid_collector/api_client.py")
        tree=ast.parse(text)
        method=next(n for c in tree.body if isinstance(c,ast.ClassDef) for n in c.body
                    if isinstance(n,ast.FunctionDef) and n.name=="_fetch_all_pages")
        mod=ast.Module(body=[method]);ast.fix_missing_locations(mod)
        ns={"MAX_PAGES":200};exec(compile(mod,"method","exec"),ns)
        calls=[]
        def request(endpoint,p): calls.append(p); return payload([],0)
        obj=types.SimpleNamespace(base_url=AWARD.rsplit("/",1)[0],_request=request)
        ns["_fetch_all_pages"](obj,"getOpengResultListInfoCnstwk",
            {"inqryBgnDt":"202612010000","inqryEndDt":"202612202359","numOfRows":100})
        self.assertEqual(len(calls),3)
        obj._request=lambda e,p:None
        with self.assertRaises(RuntimeError):
            ns["_fetch_all_pages"](obj,"getOpengResultListInfoCnstwk",
                {"inqryBgnDt":"202612010000","inqryEndDt":"202612202359","numOfRows":100})

    def test_gon_manual_hours_preserve_all_minutes(self):
        text=source("seri_Alarm_Server3/gd_2512.py")
        ns={"datetime":dt};functions(text,{"collect_bids"},ns);outer=ns["collect_bids"]
        calls=[]
        def inner(*args,**kw): calls.append(kw);return {"X":[]},0
        ns["collect_bids"]=inner
        end=dt.datetime(2026,12,22,12,0)
        outer("TEST_ONLY",[],0,["X"],hours=300,_period_end=end)
        self.assertGreater(len(calls),1)
        self.assertEqual(calls[0]["_period_begin"],end-dt.timedelta(hours=300))
        self.assertEqual(calls[-1]["_period_end"],end)
        for a,b in zip(calls,calls[1:]):
            self.assertEqual(b["_period_begin"],a["_period_end"]+dt.timedelta(minutes=1))

    def test_legacy_transport_gets_explicit_fields(self):
        calls=[]
        def get(url,params,timeout):
            calls.append(params);return types.SimpleNamespace(raise_for_status=lambda:None,json=lambda:payload([],0))
        ns={"requests":types.SimpleNamespace(get=get),"DEFAULT_ROWS":100}
        functions(source("g2b/publicdata_notice.py"),{"fetch_publicdata"},ns)
        ns["fetch_publicdata"]("https://apis.data.go.kr","/test","TEST_ONLY",
            extra_params={"inqryBgnDt":"202612010000","inqryEndDt":"202612012359","inqryDiv":1})
        self.assertEqual(calls[0]["inqryBgnDt"],"202612010000")
        self.assertEqual(calls[0]["type"],"json")
        text=source("g2b/publicdata_notice.py")
        self.assertIn('ap.add_argument("--from-dt"',text)
        self.assertNotIn('default=3)',text)


    def test_legacy_key_is_decoded_once_before_requests(self):
        calls=[]
        def get(url,params,timeout):
            calls.append(params);return types.SimpleNamespace(raise_for_status=lambda:None,json=lambda:payload([],0))
        ns={"requests":types.SimpleNamespace(get=get),"DEFAULT_ROWS":100}
        functions(source("g2b/publicdata_notice.py"),{"fetch_publicdata"},ns)
        ns["fetch_publicdata"]("https://example.invalid","/test","TEST%2BONLY%3D")
        self.assertEqual(calls[0]["serviceKey"],"TEST+ONLY=")

    def test_runner_preserves_arguments_and_real_exit_code_without_notifications(self):
        text=source("g2b/run_publicdata.sh")
        # Drop the existing notification branch before executing any fixture.
        text=text[:text.index("# 오류 감지 시 알림톡 전송")]+'\nexit "$RC"\n'
        with tempfile.TemporaryDirectory() as folder:
            Path(folder,"logs").mkdir()
            for rc in (0,7):
                fixture=text.replace("/home/pi/g2b",folder)
                original="/usr/bin/python3 -u "+folder+"/publicdata_notice.py"
                command=sys.executable+" -c 'import sys,json; print(json.dumps(sys.argv[1:])); sys.exit("+str(rc)+")'"
                self.assertIn(original,fixture)
                fixture=fixture.replace(original,command)
                run=subprocess.run(["bash"],input=fixture,text=True,capture_output=True)
                self.assertEqual(run.returncode,rc)
                logs=list(Path(folder,"logs").glob("publicdata_*.log"))
                lines=logs[-1].read_text().splitlines()
                args=next(json.loads(line) for line in reversed(lines) if line.startswith("[\"--ind\""))
                self.assertIn("--ind",args);self.assertIn("--regions",args);self.assertIn("--due_to",args)


if __name__=="__main__": unittest.main(verbosity=2)
