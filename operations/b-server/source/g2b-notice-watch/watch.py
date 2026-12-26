#!/usr/bin/env python3
"""Read-only official G2B operator notices. No bid API calls or outbound alerts."""
import datetime as dt, fcntl, hashlib, json, os, re, sys, time, traceback
from pathlib import Path
from zoneinfo import ZoneInfo
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
HOME=Path(__file__).resolve().parent
URL="https://www.g2b.go.kr/ehelpdesk/R23AB00000134L_01/"
KST=ZoneInfo("Asia/Seoul")
MAX_PAGES=10
SYSTEM=re.compile(r"점검|장애|중단|복구|정상화|다운로드|첨부|API|오픈.?API|데이터|호출|조회.?기간|인증|응답|접속|시스템|서비스|업로드",re.I)
def now(): return dt.datetime.now(KST)
def norm(s): return re.sub(r"\s+"," ",s or "").strip()
def read(name,default):
    p=HOME/name
    return json.loads(p.read_text()) if p.exists() else default
def save(name,data):
    p=HOME/name; tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    os.replace(tmp,p)
def parse(s): return dt.datetime.strptime(s,"%Y/%m/%d %H:%M:%S").replace(tzinfo=KST)
def rows(d):
    return d.execute_script("""return [...document.querySelectorAll('tr.grid_body_row')].filter(r=>r.querySelector('td[col_id=pstNm] a')).map(r=>Object.fromEntries(['pstNo','pstNm','inptDt','clsfPritmSqno'].map(k=>{let e=r.querySelector('td[col_id='+k+']');return [k,e?.querySelector('select')?.selectedOptions[0]?.textContent||e?.textContent.trim()||'']})))""")
def goto_page(d,w,page):
    e=d.find_element(By.ID,f"mf_wfm_container_pglPst_page_{page}")
    prior=rows(d); d.execute_script("arguments[0].click()",e)
    w.until(lambda d: rows(d) and rows(d)!=prior);time.sleep(.6)
def ready_list(d,w):
    w.until(lambda d: len(rows(d))>0 and all(x["pstNo"].isdigit() and x["inptDt"] for x in rows(d)))
def detail(d,w,r):
    old=rows(d)
    e=d.find_element(By.XPATH,f"//tr[td[@col_id='pstNo' and normalize-space(.)='{r['pstNo']}']]//td[@col_id='pstNm']//a")
    d.execute_script("arguments[0].click()",e)
    def get(d):
        return d.execute_script("""let q=s=>document.querySelector(s);return {title:q('#mf_wfm_container_tbxPstNm')?.textContent||'',body:q('#mf_wfm_container_tbxPstCn')?.innerText||'',posted:q('#mf_wfm_container_ibxInptDt')?.value||'',modified:q('#mf_wfm_container_ibxChgDt')?.value||'',attachments:[...document.querySelectorAll('#mf_wfm_container_subCtt tr.grid_body_row')].map(r=>r.innerText.trim()).filter(Boolean)}""")
    def valid(d):
        x=get(d)
        return x if norm(x["title"])==norm(r["pstNm"]) and x["posted"]==r["inptDt"] else False
    w.until(valid); time.sleep(1.5)
    a=valid(d)
    if not a: raise RuntimeError("Detail identity lost "+r["pstNo"])
    # Attachment-only notices are retained with explicit empty body.
    a.update(id=r["pstNo"],category=r["clsfPritmSqno"],url=URL,checked_at=now().isoformat())
    a["fingerprint"]=hashlib.sha256(json.dumps([norm(a["title"]),norm(a["body"]),a["modified"],a["category"],a["attachments"]],ensure_ascii=False).encode()).hexdigest()
    d.execute_script("document.querySelector('#mf_wfm_container_btnLst').click()")
    ready_list(d,w)
    # Restore original list page if UI reset to first page.
    if r["pstNo"] not in [x["pstNo"] for x in rows(d)]:
        for p in range(2,MAX_PAGES+1):
            goto_page(d,w,p)
            if r["pstNo"] in [x["pstNo"] for x in rows(d)]:break
        else:raise RuntimeError("Could not restore page "+r["pstNo"])
    return a
def collect(state):
    opts=Options(); opts.binary_location="/usr/bin/google-chrome-stable"
    for arg in ["--headless=new","--disable-dev-shm-usage","--window-size=1440,1000"]:opts.add_argument(arg)
    d=webdriver.Chrome(options=opts);d.set_page_load_timeout(40);w=WebDriverWait(d,30)
    checked=[]; errors=[]; events=[]; pages=0; recent_covered=False
    try:
        d.get(URL);ready_list(d,w)
        for page in range(1,MAX_PAGES+1):
            if page>1: goto_page(d,w,page)
            rs=rows(d);pages+=1
            if page>1 and max(parse(r["inptDt"]) for r in rs)<now()-dt.timedelta(days=7):recent_covered=True
            for r in rs:
                stamp=parse(r["inptDt"]); age=now()-stamp
                candidate=bool(SYSTEM.search(r["pstNm"])) or r["clsfPritmSqno"]=="장애"
                # Every recent notice is read; older system notices once a day.
                if age>dt.timedelta(days=7) and not(candidate and age<=dt.timedelta(days=45)):continue
                prev=state.get(r["pstNo"],{})
                if age>dt.timedelta(days=7) and prev.get("checked_at") and now()-dt.datetime.fromisoformat(prev["checked_at"])<dt.timedelta(hours=24) and norm(prev.get("title"))==norm(r["pstNm"]):continue
                a=detail(d,w,r);checked.append(a["id"])
                if prev.get("fingerprint")!=a["fingerprint"]:
                    events.append({"event":"new" if not prev else "modified","candidate":candidate,"observed_at":now().isoformat(),**a})
                state[a["id"]]=a
                time.sleep(1)
            if page>1 and max(parse(r["inptDt"]) for r in rs)<now()-dt.timedelta(days=45):break
        # The bounded page scan is a sample; do not treat it as exhaustive if newest row still in range.
        if pages==MAX_PAGES and max(parse(r["inptDt"]) for r in rs)>=now()-dt.timedelta(days=45):errors.append("45-day coverage not exhaustive; ten-page cap")
        if not recent_covered:errors.append("Recent seven-day coverage not confirmed")
        return checked,events,errors,pages,recent_covered
    finally:d.quit()
def main():
    with (HOME/"watch.lock").open("w") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        started=now(); last=read("status.json",{})
        if "--force" not in sys.argv and last.get("status") in ("ok","partial") and last.get("recent_7d_covered") and (started-dt.datetime.fromisoformat(last["started_at"])).total_seconds()<2700:return
        state=read("state.json",{}); baseline=not state
        try:
            checked,events,errors,pages,recent_covered=collect(state)
            if not checked: raise RuntimeError("No notice detail verified")
            ledger=read("events.json",[]);keys={(e["id"],e["fingerprint"]) for e in ledger}
            ledger.extend(dict(e,baseline=baseline) for e in events if (e["id"],e["fingerprint"]) not in keys)
            save("events.json",ledger);save("state.json",state)
            result={"status":"partial" if errors else "ok","source":URL,"started_at":started.isoformat(),"finished_at":now().isoformat(),"verified_notice_ids":checked,"pages":pages,"recent_7d_covered":recent_covered,"new_or_modified":len(events),"baseline":baseline,"warnings":errors,"last_success_at":now().isoformat(),"no_send":True}
            save("status.json",result);print(json.dumps(result,ensure_ascii=False))
        except Exception as e:
            result={"status":"incomplete","source":URL,"started_at":started.isoformat(),"finished_at":now().isoformat(),"error":str(e)[:1500],"last_success_at":last.get("last_success_at"),"no_send":True}
            save("status.json",result);print(json.dumps(result,ensure_ascii=False));traceback.print_exc();sys.exit(1)
if __name__=="__main__":main()
