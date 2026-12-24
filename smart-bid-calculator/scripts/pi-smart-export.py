#!/usr/bin/env python3
"""Export cached official labels and matched rules. No network, SMS or DB writes.

Run beside the existing bid-result-watch modules on the Pi. Treat estimated_price
as procurement estimated value; only planned_amount labels actual appraisal rate.
"""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path('/home/pi/bid-result-watch')


def number(value):
    if value is None or value == '':
        return ''
    from decimal import Decimal
    return format(Decimal(str(value)).normalize(), 'f')


def export(root=ROOT):
    import sys
    sys.path.insert(0, str(root))
    import evaluation
    from rulebook import read_workbook
    from openpyxl import load_workbook
    rules = Path('/mnt/vol1/bid/입찰결과/입찰가격_기준관리.xlsx')
    if not rules.exists():
        rules = root / '입찰가격_기준관리.xlsx'
    evaluation._RULES = read_workbook(str(rules))
    rule_hash = hashlib.sha256(rules.read_bytes()).hexdigest()[:12]
    con = sqlite3.connect('file:' + str(root / 'state/results.sqlite3') + '?mode=ro', uri=True)
    try:
        jobs = con.execute("SELECT payload,state,updated FROM jobs WHERE state IN ('pending','complete','review')").fetchall()
        files = con.execute('SELECT path,saved_at FROM files').fetchall()
    finally:
        con.close()
    unique = {}
    for payload, state, updated in jobs:
        job = json.loads(payload)
        if job.get('kind') not in ('공사', '물품') or not job.get('deadline') or not str(job.get('bid_no') or '').strip():
            continue
        number_key = job['bid_no'] + '-' + job.get('order', '')
        groups = job.get('price_groups') or {'': {}}
        for group, values in groups.items():
            meta = dict(job.get('evaluation') or {})
            meta.update(values)
            cls, rb = group.split(':') if ':' in group else ('', '')
            paths = [(p, at) for p, at in files if Path(p).name.startswith(number_key + '_' + cls + '_' + rb + '_') and Path(p).is_file()] if cls else []
            first = own_amount = ''
            own_rank = None
            # Used solely as after-opening outcome labels, never pre-bid features.
            for path, saved in paths:
                workbook = load_workbook(path, read_only=True, data_only=True)
                try:
                    sheet = workbook.worksheets[0]
                    for rank, company, _biz, _ceo, amount in sheet.iter_rows(min_row=14, max_row=min(sheet.max_row or 200, 200), min_col=2, max_col=6, values_only=True):
                        if rank == 1 and amount is not None:
                            first = number(amount)
                        if company and '세리공영' in str(company) and isinstance(rank, (float, int)):
                            own_rank, own_amount = int(rank), number(amount)
                finally:
                    workbook.close()
            profile = evaluation.profile(job, meta)
            family = profile['family'] if profile else ''
            basis = str(meta.get('basis_name', '')) + ' ' + str(meta.get('result_basis', ''))
            if not family and ('지방자치단체' in basis or meta.get('result_basis') == '행자부'):
                family = '지자체'
            elif not family and ('조달청' in basis or meta.get('result_basis') == '조달청'):
                family = '조달청'
            rule = None
            if profile:
                rule = {k: profile[k] for k in ('label','family','uses_a','lower_percent','maximum','coefficient','center','floor','cap_ratio','cap_score','source','effective')}
                rule['id'] = rule_hash + ':' + profile['label']
            notice_date = str(meta.get('original_notice_date') or meta.get('notice_date') or '')[:10]
            regime = {'a':'not_applicable' if job['kind']=='물품' else ('apply' if profile and profile['uses_a'] else 'not_applicable' if profile else 'unknown'),
                      'cost':'not_applicable' if job['kind']=='물품' else 'unknown',
                      'noticeDate':notice_date,'source':profile['source'] if profile else ''}
            # Different legal commencement dates, only after an explicitly matched
            # competitive rule and notice date. Unknown institutions stay unknown.
            if job['kind']=='공사' and profile and notice_date:
                starts={'지자체':'2023-07-12','조달청':'2020-05-27'}
                start=starts.get(profile['family'])
                if start:
                    regime['cost']='apply' if notice_date>=start else 'not_applicable'
            actual = meta.get('planned_amount') if cls else None
            # Files' registered initial save time proves when labels were available.
            observed = min((at for _, at in paths), default=updated)
            item = dict(key=':'.join((job['source'],number_key,cls,rb)),number=number_key,
                title=job.get('title',''),kind=job['kind'],agency=meta.get('agency',''),
                industry=job.get('industry',''),region=job.get('region',''),deadline=job['deadline'],
                observedAt=observed,sourceUrl=job.get('source_url',''),source=job['source'],family=family,
                baseAmount=number(meta.get('base_amount')),plannedAmount=number(actual),
                aValue=number(meta.get('a_value')),netCost=number(meta.get('pure_cost_base')),
                lowerPercent=number(meta.get('published_lower_percent') if meta.get('published_lower_percent') is not None else (profile['lower_percent'] if profile else None)),
                rule=rule,firstBidAmount=first,ownRank=own_rank,ownBidAmount=own_amount,
                classification=cls,rebid=rb,priceRegime=regime)
            prior = unique.get(item['key'])
            if prior is None or (not prior['plannedAmount'] and item['plannedAmount']):
                unique[item['key']] = item
    return list(unique.values())


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=str(ROOT))
    args = ap.parse_args()
    print(json.dumps({'records': export(Path(args.root))}, ensure_ascii=False, separators=(',', ':')))
