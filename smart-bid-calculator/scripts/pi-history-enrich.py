#!/usr/bin/env python3
"""Bounded, resumable official-result backfill beside bid-result-watch.

Uses the existing watch.lock, API key and calls ledger. Never discovers calendar
events, sends messages, submits bids, or changes live jobs/evaluation caches.
Successful endpoint responses are immutable evidence. Historical labels become
available now, not retroactively. A missing amount is never reconstructed.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from urllib.parse import urlparse

KST = timezone(timedelta(hours=9))
RESULT_SOURCE = 'https://www.data.go.kr/data/15129397/openapi.do'
NOTICE_SOURCE = 'https://www.data.go.kr/data/15129394/openapi.do'


def stamp():
    return datetime.now(KST).isoformat(timespec='seconds')


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w') as out:
        json.dump(value, out, ensure_ascii=False, separators=(',', ':'))
    tmp.chmod(0o600)
    tmp.replace(path)


def exact(rows, number, order):
    return [r for r in rows if str(r.get('bidNtceNo', '')) == number
            and str(r.get('bidNtceOrd', '')).zfill(3) == order]


def money(v):
    s = str(v if v is not None else '').replace(',', '').strip()
    if not re.fullmatch(r'\d+(?:\.0+)?', s):
        return ''
    return str(int(Decimal(s)))


def first_prices(rows):
    values = {money(r.get('bidprcAmt')) for r in rows
              if str(r.get('opengRank', '')).strip() == '1'}
    if '' in values or not values or len(values) != 1:
        return '', len(values), '1순위 금액 누락 또는 동순위 금액 충돌'
    return next(iter(values)), sum(str(r.get('opengRank', '')).strip() == '1' for r in rows), ''


def schema(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS queue(number TEXT PRIMARY KEY, opened TEXT, payload TEXT,
      state TEXT DEFAULT 'pending', next_check TEXT DEFAULT '', attempts INTEGER DEFAULT 0,
      updated TEXT DEFAULT '', reason TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS endpoints(cache_key TEXT PRIMARY KEY, fetched TEXT, path TEXT);
    CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, calls INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS outcomes(key TEXT PRIMARY KEY, number TEXT, payload TEXT, updated TEXT);
    ''')
    db.commit()


def seed(db, path):
    added = 0
    with Path(path).open() as source:
        for line in source:
            r = json.loads(line)
            if not re.fullmatch(r'R\d{2}BK\d{8}-\d{3}', r.get('number', '')):
                continue
            if r.get('kind') != '공사' or r.get('industry') not in ('기계설비', '소방') or r.get('labelConflict'):
                continue
            added += db.execute('INSERT OR IGNORE INTO queue(number,opened,payload) VALUES(?,?,?)',
              (r['number'], r['openedAt'], json.dumps(r, ensure_ascii=False))).rowcount
    db.commit()
    return added


class Fetch:
    def __init__(self, api, ledger, db, state, run_limit, daily_limit, reserve):
        self.api, self.ledger, self.db, self.state = api, ledger, db, state
        self.run_limit, self.daily_limit, self.reserve = run_limit, daily_limit, reserve
        self.used = 0
        self.limit = api.limit

    def get(self, operation, params, base=None):
        day = datetime.now(KST).date().isoformat()
        key = hashlib.sha256(json.dumps([base, operation, params], sort_keys=True).encode()).hexdigest()
        cached = self.db.execute('SELECT fetched,path FROM endpoints WHERE cache_key=?', (key,)).fetchone()
        if cached:
            evidence = json.loads(Path(cached[1]).read_text())
            if evidence['rows'] or datetime.fromisoformat(cached[0]) > datetime.now(KST)-timedelta(days=30):
                return evidence['rows'], {'path': cached[1], 'sha256': hashlib.sha256(Path(cached[1]).read_bytes()).hexdigest(), 'fetchedAt': cached[0]}
        # Reuse the live worker's complete official rank response first.
        if operation=='getOpengResultListInfoOpengCompt':
            name=params.get('bidNtceNo','')+'-'+params.get('bidNtceOrd','')+'.json'
            for path in sorted((self.state.parent/'raw').glob('*/'+name),reverse=True):
                saved=json.loads(path.read_text());rows=saved.get('rows',[])
                if saved.get('api_source') and rows and len(exact(rows,params['bidNtceNo'],params['bidNtceOrd']))==len(rows) and any(str(r.get('opengRank','')).strip()=='1' for r in rows):
                    return rows,{'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'fetchedAt':saved.get('fetched_at',''),'reusedLive':True}
        from watch import WaitResult
        before = self.ledger.execute('SELECT COUNT(*) FROM calls WHERE day=?', (day,)).fetchone()[0]
        daily = self.db.execute('SELECT calls FROM usage WHERE day=?', (day,)).fetchone()
        remaining = min(self.run_limit-self.used, self.daily_limit-(daily[0] if daily else 0), self.limit-self.reserve-before)
        if remaining <= 0:
            raise WaitResult('과거보완 호출 예산 대기')
        # Api enforces this ceiling before EVERY page, not just the first page.
        self.api.limit = before + remaining
        try:
            rows = self.api.fetch(operation, params, **({'base':base} if base else {}))
        finally:
            after = self.ledger.execute('SELECT COUNT(*) FROM calls WHERE day=?', (day,)).fetchone()[0]
            delta = after-before
            self.used += delta
            self.db.execute('INSERT INTO usage VALUES(?,?) ON CONFLICT(day) DO UPDATE SET calls=calls+excluded.calls', (day,delta))
            self.db.commit()
        at = stamp()
        path = self.state/'evidence'/(key+'.json')
        atomic(path, dict(operation=operation, params=params, fetchedAt=at, rows=rows))
        self.db.execute('INSERT OR REPLACE INTO endpoints VALUES(?,?,?)', (key,at,str(path)))
        self.db.commit()
        return rows, {'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'fetchedAt':at}


def collect(seed_row, fetch):
    import evaluation
    from watch import ranked_groups, WaitResult
    number, order = seed_row['number'].rsplit('-',1)
    all_ranks, rank_proof = fetch.get('getOpengResultListInfoOpengCompt', {'bidNtceNo':number,'bidNtceOrd':order})
    ranks = exact(all_ranks,number,order)
    groups = ranked_groups(ranks, {'bid_no':number,'order':order})
    if not groups:
        raise WaitResult('공식 1순위 미공개 또는 공사외 결과')
    notices, notice_proof = fetch.get('getBidPblancListInfoCnstwk', {'inqryDiv':'2','bidNtceNo':number}, evaluation.NOTICE_BASE)
    notices = exact(notices,number,order)
    if len(notices)!=1:
        raise WaitResult('과거 공고 정확차수 기준 확인 필요')
    row = notices[0]
    meta = evaluation.notice_metadata(row)
    prices, price_proof = fetch.get('getOpengResultListInfoCnstwkPreparPcDetail', {'inqryDiv':'2','bidNtceNo':number})
    prices = exact(prices,number,order)
    deadline = str(row.get('bidClseDt','')).strip().replace(' ','T')
    if not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?',deadline):
        raise WaitResult('실제 마감시각 미확인')
    deadline += ':00' if len(deadline)==16 else ''
    deadline += '+09:00'
    if datetime.fromisoformat(deadline)>datetime.now(KST):
        raise WaitResult('마감 이전 과거자료 불일치')
    outcomes = []
    for (cls,rb), ranked in groups.items():
        matches = [p for p in prices if str(p.get('bidClsfcNo',''))==cls and str(p.get('rbidNo',''))==rb]
        planned = {money(p.get('plnprc')) for p in matches}
        first, ties, first_error = first_prices(ranked)
        if len(planned)!=1 or '' in planned or not first:
            continue
        base = money(row.get('bssamt')) or seed_row.get('baseAmount','')
        price_base = {money(p.get('bssamt')) for p in matches if money(p.get('bssamt'))}
        if len(price_base)>1 or price_base and base and base not in price_base:
            continue
        if not base and len(price_base)==1:
            base=next(iter(price_base))
        if not base:
            continue
        job = dict(source='g2b',kind='공사',title=str(row.get('bidNtceNm') or seed_row['title']),industry=seed_row['industry'])
        profile = evaluation.profile(job,meta)
        notice_date = str(meta.get('notice_date',''))[:10]
        # Original date for a reannouncement is not inferred from its revision.
        regime = dict(a='apply' if profile and profile['uses_a'] else 'not_applicable' if profile else 'unknown',cost='unknown',noticeDate=notice_date,source=profile['source'] if profile else '')
        if profile and notice_date and profile['family'] in ('지자체','조달청'):
            start={'지자체':'2023-07-12','조달청':'2020-05-27'}[profile['family']]
            regime['cost']='apply' if notice_date>=start else 'not_applicable'
        rule = None
        if profile:
            rule={k:profile[k] for k in ('label','family','uses_a','lower_percent','maximum','coefficient','center','floor','cap_ratio','cap_score','source','effective')}
            rule['id']='historical:'+profile['family']+':'+profile['effective']+':'+profile['label']
        key=':'.join(('g2b',seed_row['number'],cls,rb))
        record=dict(key=key,number=seed_row['number'],title=job['title'],kind='공사',agency=meta.get('agency',''),industry=job['industry'],region=seed_row.get('region',''),deadline=deadline,observedAt=stamp(),sourceUrl=str(row.get('bidNtceDtlUrl') or ''),source='g2b',family=profile['family'] if profile else '',baseAmount=base,plannedAmount=next(iter(planned)),aValue='',netCost=money(row.get('bssAmtPurcnstcst')),lowerPercent=str(meta.get('published_lower_percent') or (profile['lower_percent'] if profile else '')),rule=rule,firstBidAmount=first,ownRank=None,ownBidAmount='',classification=cls,rebid=rb,priceRegime=regime)
        outcomes.append(dict(record=record,firstRankTies=ties,basis=dict(noticeDate=notice_date,name=meta.get('basis_name',''),method=meta.get('award_method',''),estimatedPrice=meta.get('estimated_price'),noticeFields=row,matchedRule=rule),proofs=[rank_proof,notice_proof,price_proof],archive=seed_row,rankRows=ranked,priceRows=matches,review=['A값 최초공고 또는 첨부 확인 필요']+([] if profile else ['당시 기준 버전·경과조치 확인 필요']),historical=True))
    if not outcomes:
        raise WaitResult('분류·재입찰별 금액 일치 확인 필요')
    return outcomes


def summary(db):
    results=[json.loads(r[0]) for r in db.execute('SELECT payload FROM outcomes')]
    return dict(updatedAt=stamp(),queue=dict(db.execute('SELECT state,count(*) FROM queue GROUP BY state')),records=len(results),firstPrices=sum(bool(x['record']['firstBidAmount']) for x in results),noticeEvidence=len(results),matchedRules=sum(x['record']['rule'] is not None for x in results),aValues=sum(bool(x['record']['aValue']) for x in results),documents=sum(any(y.get('status')=='saved' for y in x.get('documents',[])) for x in results),regimes=dict(Counter(x['record']['priceRegime']['a'] for x in results)),usage=dict(db.execute('SELECT day,calls FROM usage ORDER BY day DESC LIMIT 7')),promotion=False)


def documents(db, state, limit=2):
    """One cited PDF per notice; no inferred money and no retry storm."""
    import requests
    for payload, in db.execute('SELECT payload FROM outcomes ORDER BY number').fetchall():
        item=json.loads(payload)
        if item.get('documents') or limit<=0:continue
        fields=item['basis']['noticeFields'];proof=[]
        for i in range(1,11):
            name=fields.get('ntceSpecFileNm'+str(i),'');url=fields.get('ntceSpecDocUrl'+str(i),'')
            if not name.lower().endswith('.pdf') or not re.search('공고|입찰설명',name):continue
            if urlparse(url).scheme!='https' or urlparse(url).hostname!='www.g2b.go.kr':continue
            limit-=1;path=state/'documents'/(item['record']['number']+'.pdf');path.parent.mkdir(exist_ok=True)
            try:
                if not path.exists():
                    response=requests.get(url,timeout=(10,35),stream=True,allow_redirects=False)
                    response.raise_for_status()
                    data=bytearray()
                    for chunk in response.iter_content(65536):
                        data.extend(chunk)
                        if len(data)>10*1024*1024:raise ValueError('PDF size limit')
                    if not data.startswith(b'%PDF-'):raise ValueError('Not PDF')
                    path.write_bytes(data);path.chmod(0o600)
                text=subprocess.run(['pdftotext','-layout',str(path),'-'],check=True,capture_output=True,text=True,timeout=30).stdout
                text_path=path.with_suffix('.txt');text_path.write_text(text);text_path.chmod(0o600)
                proof=[dict(status='saved',sourceUrl=url,name=name,path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),fetchedAt=stamp(),textPath=str(text_path))]
            except (requests.RequestException,OSError,ValueError,subprocess.SubprocessError) as exc:
                proof=[dict(status='review',sourceUrl=url,name=name,error=type(exc).__name__,fetchedAt=stamp())]
            break
        item['documents']=proof or [dict(status='review',reason='공식 PDF 공고문 미제공 · HWP 별도 확인')]
        r=item['record'];db.execute('UPDATE outcomes SET payload=?,updated=? WHERE key=?',(json.dumps(item,ensure_ascii=False),stamp(),r['key']));db.commit()


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('--root',default='/home/pi/bid-result-watch');p.add_argument('--seed-file');p.add_argument('--run',action='store_true');p.add_argument('--documents',action='store_true');p.add_argument('--export',action='store_true');p.add_argument('--limit',type=int,default=100);p.add_argument('--offset',type=int,default=0);p.add_argument('--limit-calls',type=int,default=8);p.add_argument('--daily-calls',type=int,default=40);p.add_argument('--reserve',type=int,default=100)
    args=p.parse_args();root=Path(args.root);sys.path.insert(0,str(root));state=root/'state/smart-history';state.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(state/'history.sqlite3');schema(db)
    if args.seed_file:print(json.dumps({'added':seed(db,args.seed_file)},ensure_ascii=False))
    if args.export:
        for payload, in db.execute('SELECT payload FROM outcomes ORDER BY number LIMIT ? OFFSET ?',(max(1,min(args.limit,100)),max(0,args.offset))):print(payload)
        return
    if args.run:
        from watch import Api,connect,WaitResult
        import evaluation
        with (root/'state/watch.lock').open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:print('[SKIP] live result worker active');return
            config=json.loads((root/'config.private.json').read_text());evaluation.configure(config)
            ledger=connect(root/'state/results.sqlite3');api=Api(config,ledger)
            fetch=Fetch(api,ledger,db,state,max(1,min(args.limit_calls,12)),max(1,min(args.daily_calls,40)),max(100,args.reserve))
            rows=db.execute("SELECT number,payload FROM queue WHERE state!='complete' AND next_check<=? ORDER BY attempts,opened DESC LIMIT 12",(stamp(),)).fetchall()
            for number,payload in rows:
                try:
                    results=collect(json.loads(payload),fetch)
                    for result in results:
                        r=result['record'];db.execute('INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?)',(r['key'],r['number'],json.dumps(result,ensure_ascii=False),stamp()))
                    db.execute("UPDATE queue SET state='complete',attempts=attempts+1,updated=?,reason='' WHERE number=?",(stamp(),number));db.commit()
                except WaitResult as exc:
                    reason=str(exc)
                    if '예산' in reason or '한도' in reason or '429' in reason or 'API 대기' in reason:break
                    db.execute("UPDATE queue SET state='review',attempts=attempts+1,updated=?,next_check=?,reason=? WHERE number=?",(stamp(),(datetime.now(KST)+timedelta(days=30)).isoformat(),reason,number));db.commit()
                    print('[REVIEW]',number,reason)
    if args.documents:documents(db,state)
    report=summary(db);atomic(state/'summary.json',report)
    # Read-only mirror for the user's NAS; no original file is replaced.
    nas=Path('/mnt/vol1/result/nara/스마트검증')
    if os.path.ismount('/mnt/vol1'):
        atomic(nas/'보완현황.json',report)
        for key,payload in db.execute('SELECT key,payload FROM outcomes'):
            item=json.loads(payload);dest=nas/(key.replace(':','_')+'.json')
            if not dest.exists() or json.loads(dest.read_text())!=item:atomic(dest,item)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
