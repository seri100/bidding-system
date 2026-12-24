#!/usr/bin/env python3
"""Read cached XLSX result snapshots. No API, edits, or fabricated winner prices.

Deduplicate exact snapshots, retain explicit provenance and flag label conflicts.
Uses only Python's standard library so it also runs on the existing B server.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
KST = timezone(timedelta(hours=9))


def rows(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        strings = [''.join(si.itertext()) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', NS)] if 'xl/sharedStrings.xml' in names else []
        with z.open('xl/worksheets/sheet1.xml') as stream:
            header = None
            for _, node in ET.iterparse(stream, events=('end',)):
                if node.tag != '{'+NS['m']+'}row':
                    continue
                values = {}
                for cell in node.findall('m:c', NS):
                    col = re.sub(r'\d', '', cell.get('r', ''))
                    v = cell.find('m:v', NS)
                    value = v.text if v is not None else None
                    if cell.get('t') == 's' and value is not None:
                        value = strings[int(value)]
                    elif cell.get('t') == 'inlineStr':
                        inline = cell.find('m:is', NS)
                        value = ''.join(inline.itertext()) if inline is not None else None
                    values[col] = value
                if header is None:
                    header = values
                    yield None, list(values.values())
                else:
                    record = {header[col]: val for col, val in values.items() if col in header and header[col]}
                    record['_excelRow'] = int(node.get('r', 0))
                    yield record, None
                node.clear()


def text(v):
    return str(v or '').strip()


def amount(v):
    try:
        n = Decimal(str(v).replace(',', '').strip())
        return format(n.normalize(), 'f') if n.is_finite() else ''
    except (ValueError, InvalidOperation):
        return ''


def date(v):
    s = text(v)
    if not s:
        return ''
    try:
        if re.fullmatch(r'\d+(?:\.\d+)?', s):
            d = datetime(1899, 12, 30) + timedelta(seconds=round(float(s)*86400))
        else:
            d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return (d.replace(tzinfo=KST) if d.tzinfo is None else d.astimezone(KST)).isoformat(timespec='seconds')
    except (ValueError, OverflowError):
        return ''


def snapshot_time(path):
    match = re.search(r'_(\d{8})_(\d{6})(?:_|\.)', path.name)
    if match:
        try:
            return datetime.strptime(''.join(match.groups()), '%Y%m%d%H%M%S').replace(tzinfo=KST).isoformat()
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime, KST).isoformat(timespec='seconds')


def get(r, *keys):
    return next((r[k] for k in keys if r.get(k) not in (None, '', 'nan')), '')


def classify(title, code):
    codes = set(re.findall(r'(?<!\d)(?:0037|0038|0039|0040|6202)(?!\d)', code))
    if codes & {'0038','0039','0040'}:
        return '소방', 'code'
    if '6202' in codes:
        return '기계설비', 'code'
    if '0037' in codes:
        return '전기', 'code'
    # A cooling/sprinkler project name does not identify the licensed contract.
    # Ambiguous building/civil bundles stay out of the target cohort.
    if re.search(r'건축|토목|조경|천장.*교체', title):
        return '복합·검토', 'title'
    if re.search(r'전기\s*공사|공사\s*[(（]?전기[)）]?', title) and '소방' not in title:
        return '전기', 'title'
    fire = bool(re.search(r'소방(?:시설|설비|기계|전기|공사)|[（(\[·, -]소방[）)\] /·, -]', title))
    if re.search(r'기계설비|기계공사|기계\)', title) and not fire:
        return '기계설비', 'title'
    if fire or '스프링클러' in title:
        return '소방', 'title'
    if re.search(r'기계설비|냉난방|냉방|난방|공조|환기설비|보일러|기계공사|기계\)', title):
        return '기계설비', 'title'
    if re.search(r'전기공사|전기\)', title):
        return '전기', 'title'
    return '기타', 'title'


def scan(root, output):
    files = sorted(p for p in root.rglob('*.xlsx') if not p.name.startswith('~$'))
    by_id = {}
    seen_hashes = set()
    schemas = Counter()
    issues = Counter()
    label_conflicts = set()
    manifest = []
    total = 0
    for path in files:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        available = snapshot_time(path)
        manifest.append({'name': path.name, 'sha256': digest, 'bytes': path.stat().st_size, 'snapshotAt': available})
        if digest in seen_hashes:
            issues['identical_files'] += 1
            continue
        seen_hashes.add(digest)
        try:
            for row, head in rows(path):
                if head is not None:
                    schemas[tuple(head)] += 1
                    continue
                if not row or not text(get(row,'공고번호','입찰공고번호')):
                    continue
                total += 1
                no = text(get(row,'공고번호','입찰공고번호'))
                order = amount(get(row,'공고차수','차수','입찰공고차수')) or '0'
                order = str(int(Decimal(order))).zfill(3)
                title = text(get(row,'공고명','입찰공고명'))
                opened = date(get(row,'실개찰일시','개찰일시'))
                base = amount(get(row,'기초금액'))
                planned = amount(get(row,'예정가격'))
                if not opened or not base or not planned or Decimal(base) <= 0 or Decimal(planned) <= 0:
                    issues['invalid_date_or_price_rows'] += 1
                    continue
                y = float(Decimal(planned) / Decimal(base) * 100)
                if not 90 <= y <= 110:
                    issues['out_of_domain_rows'] += 1
                    continue
                code = text(get(row,'공종코드_공고','공종코드_notice','공종코드','업종코드'))
                industry, industry_source = classify(title, code)
                basis = text(get(row,'낙찰자선정기준','낙찰자선정적용기준내용'))
                family = '지자체' if basis in ('행자부','행정안전부','지자체') or '지방자치단체' in basis else '조달청' if basis == '조달청' else ''
                kind = text(get(row,'업무구분','공고구분'))
                if kind not in ('공사','물품','용역'):
                    kind = '분류미확인' if re.search('구매|구입|제작납품|물품|용역',title) else '공사'
                item = dict(number=no+'-'+order,title=title,openedAt=opened,availableAt=available,
                    baseAmount=base,plannedAmount=planned,actualRate=y,family=family,basis=basis,
                    industry=industry,industrySource=industry_source,code=code,
                    region=text(get(row,'참가가능지역_공고','참가가능지역_notice','참가가능지역원문','지역')),
                    agency=text(get(row,'발주기관','공고기관명','수요기관명')),
                    deadline=date(get(row,'입찰마감일시','입찰마감')),
                    aValue=amount(get(row,'A값','aValue')),netCost=amount(get(row,'순공사원가','기초순공사원가')),
                    lowerPercent=amount(get(row,'낙찰하한율','공고낙찰하한율')),
                    firstBidAmount=amount(get(row,'1순위투찰금액','1순위금액')),
                    winnerAmount=amount(get(row,'낙찰금액','낙찰자투찰금액')),
                    winnerRate=amount(get(row,'투찰률(raw)','투찰률_raw','투찰률')),
                    participants=amount(get(row,'참여업체수','참가업체수')),
                    kind=kind,sourceFile=path.name,sourceRow=row['_excelRow'],sourceHash=digest,
                    classification=text(get(row,'입찰분류번호')),rebid=text(get(row,'재입찰번호')))
                key = (item['number'],item['classification'],item['rebid'])
                old = by_id.get(key)
                if old:
                    issues['duplicate_rows'] += 1
                    if (old['baseAmount'],old['plannedAmount'],old['openedAt']) != (base,planned,opened):
                        label_conflicts.add(key)
                    # Merge supplements only for the exact same label snapshot.
                    else:
                        if available < old['availableAt']:
                            old.update(availableAt=available,sourceFile=path.name,sourceHash=digest)
                        for k,v in item.items():
                            if k not in ('industry','industrySource') and v not in ('',None) and old.get(k) in ('',None):
                                old[k] = v
                        if industry_source == 'code' and old['industrySource'] != 'code':
                            old.update(industry=industry,industrySource='code',code=code)
                else:
                    by_id[key] = item
        except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as exc:
            issues['unreadable_files'] += 1
            manifest[-1]['error'] = type(exc).__name__
    records = sorted(by_id.values(), key=lambda r:(r['openedAt'],r['number']))
    for r in records:
        key = (r['number'],r['classification'],r['rebid'])
        r['labelConflict'] = key in label_conflicts
    fields = ['deadline','family','code','region','agency','aValue','netCost','lowerPercent','firstBidAmount','winnerAmount']
    stats = dict(files=len(files),uniqueFileHashes=len(seen_hashes),rawRows=total,uniqueRecords=len(records),
        labelConflicts=len(label_conflicts),issues=dict(issues),
        first=records[0]['openedAt'] if records else '',last=records[-1]['openedAt'] if records else '',
        openingDays=len(set(r['openedAt'][:10] for r in records)),
        industry=dict(Counter(r['industry'] for r in records)),kinds=dict(Counter(r['kind'] for r in records)),
        availability={k:sum(bool(r.get(k)) for r in records) for k in fields},
        schemas=[dict(count=count,columns=list(head)) for head,count in schemas.items()])
    output.mkdir(parents=True,exist_ok=True)
    (output/'history.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False,separators=(',',':')) for r in records)+'\n')
    (output/'inventory.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2))
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    print(json.dumps(stats,ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    scan(args.root,args.output)
